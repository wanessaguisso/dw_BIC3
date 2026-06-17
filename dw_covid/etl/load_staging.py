import time
import tempfile
from pathlib import Path
import utils
try:
    from . import config
except Exception:
    import config
from connection import get_connection

logger = utils.setup_logger('load_staging')

def load_staging_data():
    """Carrega dados do Parquet (preferido) ou CSV para a tabela de staging stg.notificacao_raw usando COPY."""
    logger.info("Iniciando carga da Staging Area...")

    project_dir = Path(__file__).resolve().parents[1]
    repo_root = project_dir.parent

    parquet_candidates = [
        project_dir / 'data' / 'MICRODADOS.parquet',
        repo_root / 'data' / 'MICRODADOS.parquet',
        Path.cwd() / 'data' / 'MICRODADOS.parquet',
    ]

    csv_candidates = [
        project_dir / 'data' / config.CSV_FILENAME,
        repo_root / 'data' / config.CSV_FILENAME,
        Path.cwd() / 'data' / config.CSV_FILENAME,
        Path(config.CSV_PATH).resolve(),
    ]

    parquet_path = None
    for p in parquet_candidates:
        if p.exists():
            parquet_path = str(p)
            break

    csv_path = None
    for c in csv_candidates:
        if c.exists():
            csv_path = str(c)
            break

    if parquet_path is None and csv_path is None:
        logger.error('Nem Parquet nem CSV foram encontrados nos caminhos esperados:')
        for p in parquet_candidates + csv_candidates:
            logger.error(f' - {p}')
        raise FileNotFoundError('Nenhum arquivo de origem encontrado para carregamento')

    if parquet_path is not None:
        logger.info(f"Arquivo Parquet encontrado: {parquet_path}. Usarei o Parquet para carga.")
    else:
        logger.info(f"Arquivo Parquet não encontrado; utilizando CSV de fallback: {csv_path}")

    start_time = time.time()
    temp_csv_path = None
    
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        # Limpar staging antes da carga
        logger.info("Truncando tabela stg.notificacao_raw...")
        cursor.execute("TRUNCATE TABLE stg.notificacao_raw;")
        
        # O comando COPY é a forma mais rápida de popular dados brutos no PostgreSQL
        # Usamos o header para mapear as colunas e DELIMITER ';' pois o CSV é brasileiro
        if parquet_path:
            try:
                import pyarrow.parquet as pq
            except Exception:
                raise RuntimeError("pyarrow necessário para ler Parquet. Instale pyarrow ou converta o arquivo manualmente.")

            logger.info(f"Carregando diretamente do Parquet: {parquet_path}")
            pf = pq.ParquetFile(parquet_path)
            total_inserted = 0
            
            for batch_no, batch in enumerate(pf.iter_batches(batch_size=500_000)):
                df = batch.to_pandas()
                if df.empty:
                    continue

                logger.info(f"Inserindo chunk {batch_no + 1} com {len(df)} linhas...")
                
                # Normalizar nomes de colunas (remover espaços, etc)
                df.columns = df.columns.str.strip()
                
                # Preparar valores para INSERT
                placeholders = ', '.join(['%s'] * len(df.columns))
                cols = ', '.join(df.columns)
                insert_sql = f"INSERT INTO stg.notificacao_raw ({cols}) VALUES ({placeholders})"
                
                # Converter para tuplas
                values = [tuple(row) for row in df.values]
                
                # Executar INSERT em batch
                for i in range(0, len(values), 10000):
                    batch_values = values[i:i+10000]
                    cursor.executemany(insert_sql, batch_values)
                
                total_inserted += len(df)
                logger.info(f"✅ Chunk {batch_no + 1} inserido. Total até agora: {total_inserted:,} linhas")
            
            conn.commit()
        else:
            logger.info(f"Executando comando COPY a partir de {csv_path}...")
            with tempfile.NamedTemporaryFile(mode='w', encoding='latin1', newline='', suffix='.csv', delete=False) as temp_file:
                temp_csv_path = temp_file.name
                sanitized_lines = 0

                with open(csv_path, 'r', encoding='latin1', errors='replace') as source_file:
                    for line in source_file:
                        cleaned_line = line.replace('"', '')
                        if cleaned_line != line:
                            sanitized_lines += 1
                        temp_file.write(cleaned_line)

                logger.info(f"Arquivo CSV sanitizado: {sanitized_lines} linhas com aspas removidas.")

            with open(temp_csv_path, 'r', encoding='latin1') as f:
                cursor.copy_expert(
                    "COPY stg.notificacao_raw FROM STDIN WITH CSV HEADER DELIMITER ';' ENCODING 'LATIN1'",
                    f
                )
            
        conn.commit()
        
        # Conta as linhas carregadas
        cursor.execute("SELECT count(*) FROM stg.notificacao_raw;")
        count = cursor.fetchone()[0]
        logger.info(f"Carga concluída! {count} registros carregados na staging.")
        
    except Exception as e:
        logger.error(f"Erro durante a carga da staging: {e}")
        if 'conn' in locals() and conn:
            conn.rollback()
        raise e
    finally:
        if 'cursor' in locals() and cursor:
            cursor.close()
        if 'conn' in locals() and conn:
            conn.close()
        if temp_csv_path:
            try:
                Path(temp_csv_path).unlink(missing_ok=True)
            except Exception:
                pass
            
    elapsed = time.time() - start_time
    logger.info(f"Tempo total carga Staging: {elapsed:.2f} segundos.")

if __name__ == "__main__":
    load_staging_data()
