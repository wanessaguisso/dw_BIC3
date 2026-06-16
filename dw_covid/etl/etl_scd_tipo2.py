"""
etl_scd_tipo2.py — Slowly Changing Dimension Tipo 2

Implementa rastreamento histórico de mudanças em dimensões.
Mantém múltiplas versões com data_inicio, data_fim e flag_atual.

SCD Tipo 2 é ideal para:
- Rastrear mudanças de localidade (fusão de cidades, mudança de região)
- Auditoria e compliance (quando algo mudou)
- Análises históricas (performance por região em período específico)
"""

import time
import logging
from datetime import datetime
from connection import get_connection
from utils import setup_logger

logger = setup_logger('etl_scd_tipo2')


def create_scd_tables():
    """Cria tabelas de SCD Tipo 2 se não existirem."""
    
    logger.info("Criando tabelas SCD Tipo 2...")
    
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        # Tabela SCD para dim_localidade
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS dw.dim_localidade_scd2 (
                sk_localidade_scd2 SERIAL PRIMARY KEY,
                municipio TEXT NOT NULL,
                bairro TEXT,
                regiao_anterior TEXT,
                regiao_nova TEXT NOT NULL,
                data_inicio DATE NOT NULL DEFAULT CURRENT_DATE,
                data_fim DATE,
                flag_atual BOOLEAN NOT NULL DEFAULT TRUE,
                versao INT NOT NULL DEFAULT 1,
                motivo_mudanca TEXT
            );
        """)

        # Índices para performance (inclui índice único parcial para garantir uma
        # versão vigente por município+bairro)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_dim_localidade_scd2_municipio 
            ON dw.dim_localidade_scd2(municipio);

            CREATE INDEX IF NOT EXISTS idx_dim_localidade_scd2_periodo 
            ON dw.dim_localidade_scd2(data_inicio, data_fim);
        """)

        # Índice único parcial: apenas uma linha vigente por combinação município+bairro
        cursor.execute("""
            DO $$ BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE c.relkind = 'i' AND c.relname = 'uq_localidade_vigente') THEN
                    CREATE UNIQUE INDEX uq_localidade_vigente ON dw.dim_localidade_scd2 (municipio, bairro) WHERE flag_atual = TRUE;
                END IF;
            END $$;
        """)
        
        # Histórico de auditoria
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS dw.auditoria_scd2 (
                auditoria_id SERIAL PRIMARY KEY,
                tabela TEXT NOT NULL,
                registro_id INT,
                acao TEXT NOT NULL,
                valores_antigos JSONB,
                valores_novos JSONB,
                usuario TEXT DEFAULT CURRENT_USER,
                data_auditoria TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_auditoria_scd2_tabela 
            ON dw.auditoria_scd2(tabela, data_auditoria);
        """)
        
        conn.commit()
        logger.info("✅ Tabelas SCD Tipo 2 criadas com sucesso")
        
    except Exception as e:
        conn.rollback()
        logger.error(f"❌ Erro ao criar tabelas SCD: {e}")
        raise
    finally:
        cursor.close()
        conn.close()


def populate_initial_scd():
    """Popula SCD Tipo 2 com versão inicial de todas as localidades."""
    
    logger.info("Populando SCD Tipo 2 com versão inicial...")
    
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO dw.dim_localidade_scd2 
            (municipio, bairro, regiao_anterior, regiao_nova, data_inicio, flag_atual, versao)
            SELECT DISTINCT 
                municipio, 
                bairro, 
                regiao_es AS regiao_anterior,
                regiao_es AS regiao_nova,
                CURRENT_DATE,
                TRUE,
                1
            FROM dw.dim_localidade
            WHERE municipio != 'Desconhecido'
            ON CONFLICT (municipio, bairro) DO NOTHING;
        """)
        
        affected = cursor.rowcount
        logger.info(f"✅ {affected:,} localidades inseridas em SCD inicial")
        
        conn.commit()
        
    except Exception as e:
        conn.rollback()
        logger.error(f"❌ Erro ao popular SCD inicial: {e}")
        raise
    finally:
        cursor.close()
        conn.close()


def detect_and_track_changes():
    """Detecta mudanças em localidades e cria nova versão com SCD Tipo 2."""
    
    logger.info("Detectando mudanças em localidades...")
    
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        # Encontrar mudanças (onde a região atual é diferente da última versão vigente)
        cursor.execute("""
            UPDATE dw.dim_localidade_scd2 scd
            SET flag_atual = FALSE,
                data_fim = CURRENT_DATE - INTERVAL '1 day'
            WHERE flag_atual = TRUE
              AND EXISTS (
                  SELECT 1 FROM dw.dim_localidade dl
                  WHERE dl.municipio = scd.municipio
                    AND dl.bairro = scd.bairro
                    AND dl.regiao_es != scd.regiao_nova
              );
        """)
        
        alteradas = cursor.rowcount
        
        # Inserir nova versão para localidades que mudaram
        if alteradas > 0:
            cursor.execute("""
                INSERT INTO dw.dim_localidade_scd2 
                (municipio, bairro, regiao_anterior, regiao_nova, data_inicio, flag_atual, versao, motivo_mudanca)
                SELECT DISTINCT
                    dl.municipio,
                    dl.bairro,
                    scd.regiao_nova AS regiao_anterior,
                    dl.regiao_es AS regiao_nova,
                    CURRENT_DATE,
                    TRUE,
                    (SELECT COALESCE(MAX(versao), 0) + 1 
                     FROM dw.dim_localidade_scd2 
                     WHERE municipio = dl.municipio AND bairro = dl.bairro),
                    'Mudança de região detectada em carregamento incremental'
                FROM dw.dim_localidade dl
                INNER JOIN dw.dim_localidade_scd2 scd 
                    ON dl.municipio = scd.municipio AND dl.bairro = scd.bairro
                WHERE scd.flag_atual = FALSE
                  AND dl.regiao_es != scd.regiao_nova;
            """)
            
            novas_versoes = cursor.rowcount
            logger.info(f"✅ {alteradas:,} localidades alteradas, {novas_versoes:,} novas versões criadas")
        else:
            logger.info("✅ Nenhuma mudança detectada")
        
        conn.commit()
        
    except Exception as e:
        conn.rollback()
        logger.error(f"❌ Erro ao detectar mudanças: {e}")
        raise
    finally:
        cursor.close()
        conn.close()


def audit_scd_changes(tabela, registro_id, acao, valores_antigos=None, valores_novos=None):
    """Registra mudanças em tabela de auditoria."""
    
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO dw.auditoria_scd2 (tabela, registro_id, acao, valores_antigos, valores_novos)
            VALUES (%s, %s, %s, %s, %s);
        """, (tabela, registro_id, acao, valores_antigos, valores_novos))
        
        conn.commit()
        
    except Exception as e:
        logger.error(f"❌ Erro ao registrar auditoria: {e}")
    finally:
        cursor.close()
        conn.close()


def generate_scd_report():
    """Gera relatório de mudanças SCD Tipo 2."""
    
    logger.info("Gerando relatório SCD Tipo 2...")
    
    conn = get_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            SELECT 
                municipio,
                COUNT(*) AS total_versoes,
                MIN(data_inicio) AS primeira_data,
                MAX(data_fim) AS ultima_data,
                STRING_AGG(DISTINCT regiao_nova, ' → ') AS sequencia_regioes
            FROM dw.dim_localidade_scd2
            WHERE municipio != 'Desconhecido'
            GROUP BY municipio
            ORDER BY total_versoes DESC;
        """)
        
        relatorio = cursor.fetchall()
        
        logger.info("\n" + "=" * 100)
        logger.info("RELATÓRIO SCD TIPO 2 — HISTÓRICO DE LOCALIDADES")
        logger.info("=" * 100)
        
        for linha in relatorio:
            municipio, versoes, primeira, ultima, sequencia = linha
            logger.info(f"\n📍 {municipio}")
            logger.info(f"   Versões: {versoes}")
            logger.info(f"   Período: {primeira} a {ultima if ultima else 'atual'}")
            logger.info(f"   Sequência: {sequencia}")
        
        logger.info("\n" + "=" * 100)
        
    except Exception as e:
        logger.error(f"❌ Erro ao gerar relatório: {e}")
    finally:
        cursor.close()
        conn.close()


def run_scd_tipo2_pipeline():
    """Executa pipeline completo de SCD Tipo 2."""
    
    logger.info("=" * 70)
    logger.info("INICIANDO PIPELINE SCD TIPO 2")
    logger.info("=" * 70)
    
    start_time = time.time()
    
    try:
        # 1. Criar tabelas SCD
        create_scd_tables()
        
        # 2. Verificar se é primeira carga
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM dw.dim_localidade_scd2;")
        count = cursor.fetchone()[0]
        cursor.close()
        conn.close()
        
        if count == 0:
            logger.info("Primeira carga detectada — populando versão inicial")
            populate_initial_scd()
        
        # 3. Detectar e rastrear mudanças
        detect_and_track_changes()
        
        # 4. Gerar relatório
        generate_scd_report()
        
        elapsed = time.time() - start_time
        logger.info("=" * 70)
        logger.info(f"✅ PIPELINE SCD TIPO 2 CONCLUÍDO ({elapsed:.2f}s)")
        logger.info("=" * 70)
        
    except Exception as e:
        logger.error(f"❌ Erro no pipeline SCD: {e}")
        raise


if __name__ == '__main__':
    run_scd_tipo2_pipeline()
