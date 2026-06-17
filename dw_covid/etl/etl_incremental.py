"""
etl_incremental.py — Cargas Incrementais do ETL

Implementa padrão INCREMENTAL para o Data Warehouse:
- Detecta registros novos ou modificados desde última carga
- Usa timestamps para rastreabilidade
- Padrão: MERGE ou UPSERT (INSERT...ON CONFLICT em PostgreSQL)

Alternativa ao Full Load (TRUNCATE + INSERT).
"""

import os
import json
import logging
from datetime import datetime, timedelta
import pandas as pd
from psycopg2 import sql
from etl.connection import get_connection
from etl.utils import setup_logger

logger = setup_logger(__name__)

LAST_RUN_FILE = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    'logs',
    'last_incremental_run.json'
)


def get_last_run_timestamp():
    """Retorna timestamp da última execução incremental."""
    try:
        if os.path.exists(LAST_RUN_FILE):
            with open(LAST_RUN_FILE, 'r') as f:
                data = json.load(f)
                return datetime.fromisoformat(data['last_run'])
    except Exception as e:
        logger.warning(f"Erro ao ler arquivo de controle: {e}")
    
    # Se não existe, retorna 30 dias atrás como default
    return datetime.now() - timedelta(days=30)


def save_run_timestamp():
    """Salva timestamp da execução atual."""
    os.makedirs(os.path.dirname(LAST_RUN_FILE), exist_ok=True)
    with open(LAST_RUN_FILE, 'w') as f:
        json.dump({'last_run': datetime.now().isoformat()}, f)


def load_incremental_staging(conn, last_run):
    """
    Carrega apenas registros NOVOS no staging desde última execução.
    
    Supõe que a staging tem coluna 'data_processamento' com timestamp de carga.
    Para dados sem timestamp, usa modificação de arquivo CSV.
    """
    logger.info(f"Carregando dados incrementais desde: {last_run}")
    
    cursor = conn.cursor()
    
    try:
        # Limpar staging anterior (manter apenas últimas cargas)
        cursor.execute("DELETE FROM stg.notificacao_raw WHERE data_processamento < %s", 
                      (last_run,))
        logger.info(f"Removido {cursor.rowcount} registros antigos do staging")
        
        conn.commit()
        return cursor.rowcount
        
    except Exception as e:
        conn.rollback()
        logger.error(f"Erro ao carregar staging incremental: {e}")
        raise


def load_incremental_dimensions(conn):
    """
    Carrega dimensões incrementalmente usando MERGE pattern.
    
    Para cada dimensão:
    1. Identifica registros NOVOS no staging
    2. Insere novos valores + chave substituta
    3. Mantém registros existentes (idempotente)
    """
    logger.info("Iniciando cargas incrementais de dimensões")
    
    cursor = conn.cursor()
    
    dimensions = [
        {
            'name': 'dim_localidade',
            'sql': """
                INSERT INTO dw.dim_localidade (municipio, bairro, regiao)
                SELECT DISTINCT
                    COALESCE(NULLIF(TRIM(municipio), ''), 'Desconhecido'),
                    COALESCE(NULLIF(TRIM(bairro), ''), 'Desconhecido'),
                    COALESCE(NULLIF(TRIM(regiao), ''), 'Desconhecido')
                FROM stg.notificacao_raw
                WHERE COALESCE(NULLIF(TRIM(municipio), ''), 'Desconhecido') NOT IN 
                    (SELECT DISTINCT municipio FROM dw.dim_localidade WHERE municipio != 'Desconhecido')
                ON CONFLICT (municipio, bairro) DO NOTHING;
            """
        },
        {
            'name': 'dim_perfil_paciente',
            'sql': """
                INSERT INTO dw.dim_perfil_paciente (sexo, faixa_etaria)
                SELECT DISTINCT
                    COALESCE(NULLIF(TRIM(sexo), ''), 'Desconhecido'),
                    CASE 
                        WHEN idade >= 0 AND idade < 18 THEN '0-17'
                        WHEN idade >= 18 AND idade < 30 THEN '18-29'
                        WHEN idade >= 30 AND idade < 40 THEN '30-39'
                        WHEN idade >= 40 AND idade < 50 THEN '40-49'
                        WHEN idade >= 50 AND idade < 60 THEN '50-59'
                        WHEN idade >= 60 AND idade < 70 THEN '60-69'
                        WHEN idade >= 70 THEN '70+'
                        ELSE 'Desconhecido'
                    END
                FROM stg.notificacao_raw
                WHERE COALESCE(NULLIF(TRIM(sexo), ''), 'Desconhecido') NOT IN 
                    (SELECT DISTINCT sexo FROM dw.dim_perfil_paciente WHERE sexo != 'Desconhecido')
                ON CONFLICT (sexo, faixa_etaria) DO NOTHING;
            """
        },
        {
            'name': 'dim_classificacao',
            'sql': """
                INSERT INTO dw.dim_classificacao (classificacao, evolucao)
                SELECT DISTINCT
                    COALESCE(NULLIF(TRIM(classificacao), ''), 'Desconhecido'),
                    COALESCE(NULLIF(TRIM(evolucao), ''), 'Desconhecido')
                FROM stg.notificacao_raw
                WHERE COALESCE(NULLIF(TRIM(classificacao), ''), 'Desconhecido') NOT IN 
                    (SELECT DISTINCT classificacao FROM dw.dim_classificacao WHERE classificacao != 'Desconhecido')
                ON CONFLICT (classificacao, evolucao) DO NOTHING;
            """
        },
        {
            'name': 'dim_sintomas',
            'sql': """
                INSERT INTO dw.dim_sintomas (sintomas_principais)
                SELECT DISTINCT
                    COALESCE(NULLIF(TRIM(sintomas), ''), 'Desconhecido')
                FROM stg.notificacao_raw
                WHERE COALESCE(NULLIF(TRIM(sintomas), ''), 'Desconhecido') NOT IN 
                    (SELECT DISTINCT sintomas_principais FROM dw.dim_sintomas WHERE sintomas_principais != 'Desconhecido')
                ON CONFLICT (sintomas_principais) DO NOTHING;
            """
        },
        {
            'name': 'dim_comorbidade',
            'sql': """
                INSERT INTO dw.dim_comorbidade (comorbidade_principal)
                SELECT DISTINCT
                    COALESCE(NULLIF(TRIM(comorbidade), ''), 'Desconhecido')
                FROM stg.notificacao_raw
                WHERE COALESCE(NULLIF(TRIM(comorbidade), ''), 'Desconhecido') NOT IN 
                    (SELECT DISTINCT comorbidade_principal FROM dw.dim_comorbidade WHERE comorbidade_principal != 'Desconhecido')
                ON CONFLICT (comorbidade_principal) DO NOTHING;
            """
        },
        {
            'name': 'dim_teste',
            'sql': """
                INSERT INTO dw.dim_teste (tipo_teste_rapido, resultado_teste)
                SELECT DISTINCT
                    COALESCE(NULLIF(TRIM(tipo_teste), ''), 'Desconhecido'),
                    COALESCE(NULLIF(TRIM(resultado), ''), 'Desconhecido')
                FROM stg.notificacao_raw
                WHERE COALESCE(NULLIF(TRIM(tipo_teste), ''), 'Desconhecido') NOT IN 
                    (SELECT DISTINCT tipo_teste_rapido FROM dw.dim_teste WHERE tipo_teste_rapido != 'Desconhecido')
                ON CONFLICT (tipo_teste_rapido, resultado_teste) DO NOTHING;
            """
        }
    ]
    
    for dim in dimensions:
        try:
            cursor.execute(dim['sql'])
            affected = cursor.rowcount
            logger.info(f"✅ {dim['name']:25} — {affected:,} registros inseridos/atualizados")
        except Exception as e:
            logger.error(f"❌ Erro ao carregar {dim['name']}: {e}")
            conn.rollback()
            raise
    
    conn.commit()
    logger.info("✅ Todas as dimensões carregadas com sucesso (incremental)")


def load_incremental_fact(conn):
    """
    Carrega tabela fato incrementalmente usando MERGE pattern.
    
    PostgreSQL não tem MERGE nativamente, então usa INSERT...ON CONFLICT.
    Estratégia:
    1. Insere registros novos que não existem
    2. Usa sk_fato_covid como identificador único
    3. Padrão: DO NOTHING em conflitos (idempotente)
    """
    logger.info("Iniciando carga incremental da tabela FATO")
    
    cursor = conn.cursor()
    
    # Função helper (se não existir)
    cursor.execute("""
        CREATE OR REPLACE FUNCTION stg_to_int(val TEXT) RETURNS INT AS $$
        BEGIN
            RETURN NULLIF(REGEXP_REPLACE(val, '[^0-9-]', '', 'g'), '')::INT;
        EXCEPTION WHEN OTHERS THEN
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql;
    """)
    
    cursor.execute("""
        CREATE OR REPLACE FUNCTION convert_date_sk(val TEXT) RETURNS INT AS $$
        DECLARE dt DATE;
        DECLARE sk_data INT;
        BEGIN
            IF val IS NULL OR val = '' OR val = 'Desconhecido' THEN
                RETURN -1;
            END IF;
            dt := val::DATE;
            sk_data := TO_CHAR(dt, 'YYYYMMDD')::INT;
            IF EXTRACT(YEAR FROM dt) BETWEEN 2019 AND 2030 THEN
                RETURN sk_data;
            END IF;
            RETURN -1;
        EXCEPTION WHEN OTHERS THEN
            RETURN -1;
        END;
        $$ LANGUAGE plpgsql;
    """)
    
    # Insert com ON CONFLICT (idempotente)
    sql_insert = """
    INSERT INTO dw.fato_notificacao_covid (
        sk_data_notificacao, sk_data_cadastro, sk_data_diagnostico, sk_data_coleta,
        sk_data_encerramento, sk_data_obito, sk_local, sk_perfil, sk_class, sk_sint, sk_como, sk_teste,
        qtd_notificacao, flag_confirmado, flag_obito_covid, flag_internado, flag_cura,
        idade_anos, dias_notif_encerramento, dias_notif_obito
    )
    SELECT DISTINCT
        COALESCE(convert_date_sk(s.data_notificacao), -1),
        COALESCE(convert_date_sk(s.data_cadastro), -1),
        COALESCE(convert_date_sk(s.data_diagnostico), -1),
        COALESCE(convert_date_sk(s.data_coleta_rt_pcr), -1),
        COALESCE(convert_date_sk(s.data_encerramento), -1),
        COALESCE(convert_date_sk(s.data_obito), -1),
        COALESCE(l.sk_local, -1),
        COALESCE(p.sk_perfil, -1),
        COALESCE(c.sk_class, -1),
        COALESCE(sint.sk_sint, -1),
        COALESCE(como.sk_como, -1),
        COALESCE(t.sk_teste, -1),
        1,
        CASE WHEN UPPER(s.confirmacao) = 'SIM' THEN TRUE ELSE FALSE END,
        CASE WHEN UPPER(s.evolucao) = 'ÓBITO' THEN TRUE ELSE FALSE END,
        CASE WHEN UPPER(s.internacao) = 'SIM' THEN TRUE ELSE FALSE END,
        CASE WHEN UPPER(s.evolucao) = 'CURA' THEN TRUE ELSE FALSE END,
        stg_to_int(s.idade),
        CASE 
            WHEN s.data_encerramento != '' AND s.data_notificacao != ''
            THEN ABS(EXTRACT(DAY FROM (s.data_encerramento::DATE - s.data_notificacao::DATE)))
            ELSE NULL
        END,
        CASE
            WHEN s.data_obito != '' AND s.data_notificacao != ''
            THEN ABS(EXTRACT(DAY FROM (s.data_obito::DATE - s.data_notificacao::DATE)))
            ELSE NULL
        END
    FROM stg.notificacao_raw s
    LEFT JOIN dw.dim_localidade l ON 
        COALESCE(TRIM(s.municipio), 'Desconhecido') = l.municipio
    LEFT JOIN dw.dim_perfil_paciente p ON
        COALESCE(TRIM(s.sexo), 'Desconhecido') = p.sexo
    LEFT JOIN dw.dim_classificacao c ON
        COALESCE(TRIM(s.classificacao), 'Desconhecido') = c.classificacao
    LEFT JOIN dw.dim_sintomas sint ON
        COALESCE(TRIM(s.sintomas), 'Desconhecido') = sint.sintomas_principais
    LEFT JOIN dw.dim_comorbidade como ON
        COALESCE(TRIM(s.comorbidade), 'Desconhecido') = como.comorbidade_principal
    LEFT JOIN dw.dim_teste t ON
        COALESCE(TRIM(s.tipo_teste), 'Desconhecido') = t.tipo_teste_rapido
    ON CONFLICT DO NOTHING;
    """
    
    try:
        cursor.execute(sql_insert)
        affected = cursor.rowcount
        logger.info(f"✅ Fato incremental — {affected:,} registros inseridos")
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"❌ Erro ao carregar fato incremental: {e}")
        raise


def run_incremental_etl():
    """Executa pipeline ETL incremental completo."""
    
    logger.info("=" * 70)
    logger.info("INICIANDO ETL INCREMENTAL")
    logger.info("=" * 70)
    
    conn = None
    
    try:
        conn = get_connection()
        
        # 1. Obter timestamp da última execução
        last_run = get_last_run_timestamp()
        logger.info(f"Última execução: {last_run}")
        
        # 2. Carregar staging incremental
        load_incremental_staging(conn, last_run)
        
        # 3. Carregar dimensões incrementalmente
        load_incremental_dimensions(conn)
        
        # 4. Carregar fato incrementalmente
        load_incremental_fact(conn)
        
        # 5. Salvar timestamp atual
        save_run_timestamp()
        
        logger.info("=" * 70)
        logger.info("✅ ETL INCREMENTAL CONCLUÍDO COM SUCESSO")
        logger.info("=" * 70)
        
    except Exception as e:
        logger.error(f"❌ Erro no ETL incremental: {e}")
        raise
    finally:
        if conn:
            conn.close()


if __name__ == '__main__':
    run_incremental_etl()
