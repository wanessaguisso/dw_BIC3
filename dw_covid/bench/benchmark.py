import time
import os
import json
import psutil
import pandas as pd
from etl import config
from etl.connection import get_engine

PROCESS = psutil.Process()

RESULTS_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'bench_results.json')


def measure_csv_load():
    """Mede tempo e memória de leitura do CSV usando pandas."""
    path = config.CSV_PATH
    start = time.time()
    df = pd.read_csv(path, sep=';', encoding='latin1')
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {'method': 'csv_read', 'elapsed_s': elapsed, 'memory_rss_bytes': mem, 'rows': len(df)}


def measure_dw_sample(limit=10000):
    """Mede tempo e memória para ler uma amostra da tabela fato via SQL."""
    engine = get_engine()
    sql = f"SELECT f.*, l.municipio FROM dw.fato_notificacao_covid f LEFT JOIN dw.dim_localidade l ON f.sk_local = l.sk_local LIMIT {limit};"
    start = time.time()
    df = pd.read_sql_query(sql, engine)
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {'method': 'dw_sample', 'elapsed_s': elapsed, 'memory_rss_bytes': mem, 'rows': len(df)}


def measure_dw_count():
    engine = get_engine()
    sql = "SELECT COUNT(*) AS total FROM dw.fato_notificacao_covid;"
    start = time.time()
    df = pd.read_sql_query(sql, engine)
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {'method': 'dw_count', 'elapsed_s': elapsed, 'memory_rss_bytes': mem, 'rows': int(df['total'].iloc[0])}


if __name__ == '__main__':
    results = []
    print('Iniciando benchmark — CSV (leitura), DW (count + amostra)')
    try:
        results.append(measure_csv_load())
    except Exception as e:
        print(f'Erro no teste CSV: {e}')
    try:
        results.append(measure_dw_count())
    except Exception as e:
        print(f'Erro no teste DW count: {e}')
    try:
        results.append(measure_dw_sample(limit=10000))
    except Exception as e:
        print(f'Erro no teste DW sample: {e}')

    # Salva resultados
    try:
        with open(RESULTS_PATH, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=2)
        print(f'Resultados salvos em {RESULTS_PATH}')
    except Exception as e:
        print(f'Erro salvando resultados: {e}')

    print('Resultados:')
    print(json.dumps(results, indent=2))
