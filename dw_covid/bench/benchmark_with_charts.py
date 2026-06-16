"""
benchmark_with_charts.py — Benchmark com visualizações gráficas

Compara performance entre:
1. CSV (leitura via Pandas)
2. DW (queries SQL via SQLAlchemy)

Gera gráficos comparativos de tempo e memória.
"""

import time
import os
import json
import psutil
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib
from etl import config
from etl.connection import get_engine

matplotlib.use('Agg')  # Usar backend não-interativo para ambientes sem display

PROCESS = psutil.Process()
RESULTS_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'bench_results.json')
CHARTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'bench_charts')

# Criar diretório de gráficos se não existir
os.makedirs(CHARTS_DIR, exist_ok=True)


def measure_csv_load():
    """Mede tempo e memória de leitura do CSV usando pandas."""
    path = config.CSV_PATH
    start = time.time()
    df = pd.read_csv(path, sep=';', encoding='latin1')
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {
        'method': 'csv_read',
        'elapsed_s': round(elapsed, 4),
        'memory_rss_bytes': mem,
        'memory_mb': round(mem / 1024 / 1024, 2),
        'rows': len(df)
    }


def measure_dw_count():
    """Mede tempo e memória para contagem simples via SQL."""
    engine = get_engine()
    sql = "SELECT COUNT(*) AS total FROM dw.fato_notificacao_covid;"
    start = time.time()
    df = pd.read_sql_query(sql, engine)
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {
        'method': 'dw_count',
        'elapsed_s': round(elapsed, 4),
        'memory_rss_bytes': mem,
        'memory_mb': round(mem / 1024 / 1024, 2),
        'rows': int(df['total'].iloc[0])
    }


def measure_dw_sample(limit=10000):
    """Mede tempo e memória para leitura com JOINs via SQL."""
    engine = get_engine()
    sql = f"""
    SELECT f.*, l.municipio, p.sexo, c.classificacao, t.tipo_teste_rapido 
    FROM dw.fato_notificacao_covid f 
    LEFT JOIN dw.dim_localidade l ON f.sk_local = l.sk_local 
    LEFT JOIN dw.dim_perfil_paciente p ON f.sk_perfil = p.sk_perfil 
    LEFT JOIN dw.dim_classificacao c ON f.sk_class = c.sk_class 
    LEFT JOIN dw.dim_teste t ON f.sk_teste = t.sk_teste 
    LIMIT {limit};
    """
    start = time.time()
    df = pd.read_sql_query(sql, engine)
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {
        'method': 'dw_sample_joins',
        'elapsed_s': round(elapsed, 4),
        'memory_rss_bytes': mem,
        'memory_mb': round(mem / 1024 / 1024, 2),
        'rows': len(df)
    }


def measure_dw_aggregation():
    """Mede tempo e memória para agregação GROUP BY via SQL."""
    engine = get_engine()
    sql = """
    SELECT 
        COALESCE(l.municipio, 'Desconhecido') AS municipio,
        COUNT(*) AS total,
        SUM(CASE WHEN f.flag_confirmado = TRUE THEN 1 ELSE 0 END) AS confirmados,
        SUM(CASE WHEN f.flag_obito_covid = TRUE THEN 1 ELSE 0 END) AS obitos
    FROM dw.fato_notificacao_covid f
    LEFT JOIN dw.dim_localidade l ON f.sk_local = l.sk_local
    GROUP BY municipio
    ORDER BY total DESC;
    """
    start = time.time()
    df = pd.read_sql_query(sql, engine)
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {
        'method': 'dw_aggregation',
        'elapsed_s': round(elapsed, 4),
        'memory_rss_bytes': mem,
        'memory_mb': round(mem / 1024 / 1024, 2),
        'rows': len(df)
    }


def measure_dw_filter():
    """Mede tempo e memória para filtros WHERE via SQL."""
    engine = get_engine()
    sql = """
    SELECT f.sk_fato_covid, f.idade_anos, f.flag_confirmado, f.flag_obito_covid,
           l.municipio, p.sexo
    FROM dw.fato_notificacao_covid f
    LEFT JOIN dw.dim_localidade l ON f.sk_local = l.sk_local
    LEFT JOIN dw.dim_perfil_paciente p ON f.sk_perfil = p.sk_perfil
    WHERE f.flag_confirmado = TRUE 
      AND f.idade_anos > 0 
      AND f.idade_anos < 150
    LIMIT 50000;
    """
    start = time.time()
    df = pd.read_sql_query(sql, engine)
    elapsed = time.time() - start
    mem = PROCESS.memory_info().rss
    return {
        'method': 'dw_filter',
        'elapsed_s': round(elapsed, 4),
        'memory_rss_bytes': mem,
        'memory_mb': round(mem / 1024 / 1024, 2),
        'rows': len(df)
    }


def generate_charts(results):
    """Gera gráficos comparativos de tempo e memória."""
    
    if len(results) < 2:
        print("⚠️ Insuficientes resultados para gerar gráficos")
        return
    
    methods = [r['method'] for r in results]
    times = [r['elapsed_s'] for r in results]
    memories = [r['memory_mb'] for r in results]
    
    # Gráfico 1: Tempo de Execução
    fig, ax = plt.subplots(figsize=(12, 6))
    colors = ['#FF6B6B' if 'csv' in m else '#4ECDC4' for m in methods]
    bars = ax.bar(methods, times, color=colors, edgecolor='black', linewidth=1.5)
    
    ax.set_ylabel('Tempo (segundos)', fontsize=12, fontweight='bold')
    ax.set_title('Comparativo de Tempo de Execução\nCSV vs Data Warehouse', fontsize=14, fontweight='bold')
    ax.grid(axis='y', alpha=0.3)
    
    # Adicionar valores nas barras
    for bar in bars:
        height = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.2f}s',
                ha='center', va='bottom', fontweight='bold')
    
    plt.xticks(rotation=45, ha='right')
    plt.tight_layout()
    plt.savefig(os.path.join(CHARTS_DIR, 'benchmark_tempo.png'), dpi=150)
    print(f"✅ Gráfico salvo: {CHARTS_DIR}/benchmark_tempo.png")
    plt.close()
    
    # Gráfico 2: Uso de Memória
    fig, ax = plt.subplots(figsize=(12, 6))
    bars = ax.bar(methods, memories, color=colors, edgecolor='black', linewidth=1.5)
    
    ax.set_ylabel('Memória (MB)', fontsize=12, fontweight='bold')
    ax.set_title('Comparativo de Uso de Memória\nCSV vs Data Warehouse', fontsize=14, fontweight='bold')
    ax.grid(axis='y', alpha=0.3)
    
    # Adicionar valores nas barras
    for bar in bars:
        height = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.0f}MB',
                ha='center', va='bottom', fontweight='bold')
    
    plt.xticks(rotation=45, ha='right')
    plt.tight_layout()
    plt.savefig(os.path.join(CHARTS_DIR, 'benchmark_memoria.png'), dpi=150)
    print(f"✅ Gráfico salvo: {CHARTS_DIR}/benchmark_memoria.png")
    plt.close()
    
    # Gráfico 3: Comparativo lado a lado
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6))
    
    # Tempo
    bars1 = ax1.bar(methods, times, color=colors, edgecolor='black', linewidth=1.5)
    ax1.set_ylabel('Tempo (segundos)', fontsize=11, fontweight='bold')
    ax1.set_title('Tempo de Execução', fontsize=12, fontweight='bold')
    ax1.grid(axis='y', alpha=0.3)
    for bar in bars1:
        height = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.2f}s', ha='center', va='bottom', fontweight='bold', fontsize=9)
    
    # Memória
    bars2 = ax2.bar(methods, memories, color=colors, edgecolor='black', linewidth=1.5)
    ax2.set_ylabel('Memória (MB)', fontsize=11, fontweight='bold')
    ax2.set_title('Uso de Memória', fontsize=12, fontweight='bold')
    ax2.grid(axis='y', alpha=0.3)
    for bar in bars2:
        height = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2., height,
                f'{height:.0f}MB', ha='center', va='bottom', fontweight='bold', fontsize=9)
    
    plt.setp(ax1.xaxis.get_majorticklabels(), rotation=45, ha='right')
    plt.setp(ax2.xaxis.get_majorticklabels(), rotation=45, ha='right')
    plt.tight_layout()
    plt.savefig(os.path.join(CHARTS_DIR, 'benchmark_comparativo.png'), dpi=150)
    print(f"✅ Gráfico salvo: {CHARTS_DIR}/benchmark_comparativo.png")
    plt.close()


def main():
    """Executa benchmark completo com múltiplas medições."""
    
    print("=" * 70)
    print("BENCHMARK — Data Warehouse vs CSV")
    print("=" * 70)
    
    results = []
    
    # 1. CSV Read
    print("\n[1/5] Medindo CSV Read...")
    try:
        result = measure_csv_load()
        results.append(result)
        print(f"✅ CSV Read: {result['elapsed_s']}s | {result['memory_mb']}MB | {result['rows']:,} linhas")
    except Exception as e:
        print(f"❌ CSV Read erro: {e}")
    
    # 2. DW Count (simples)
    print("\n[2/5] Medindo DW Count...")
    try:
        result = measure_dw_count()
        results.append(result)
        print(f"✅ DW Count: {result['elapsed_s']}s | {result['memory_mb']}MB | {result['rows']:,} linhas")
    except Exception as e:
        print(f"❌ DW Count erro: {e}")
    
    # 3. DW Sample com JOINs
    print("\n[3/5] Medindo DW Sample (JOINs)...")
    try:
        result = measure_dw_sample(10000)
        results.append(result)
        print(f"✅ DW Sample: {result['elapsed_s']}s | {result['memory_mb']}MB | {result['rows']:,} linhas")
    except Exception as e:
        print(f"❌ DW Sample erro: {e}")
    
    # 4. DW Aggregation (GROUP BY)
    print("\n[4/5] Medindo DW Aggregation...")
    try:
        result = measure_dw_aggregation()
        results.append(result)
        print(f"✅ DW Aggregation: {result['elapsed_s']}s | {result['memory_mb']}MB | {result['rows']:,} grupos")
    except Exception as e:
        print(f"❌ DW Aggregation erro: {e}")
    
    # 5. DW Filter
    print("\n[5/5] Medindo DW Filter...")
    try:
        result = measure_dw_filter()
        results.append(result)
        print(f"✅ DW Filter: {result['elapsed_s']}s | {result['memory_mb']}MB | {result['rows']:,} linhas")
    except Exception as e:
        print(f"❌ DW Filter erro: {e}")
    
    # Salvar resultados em JSON
    if results:
        output = {
            'timestamp': pd.Timestamp.now().isoformat(),
            'measurements': results
        }
        
        with open(RESULTS_PATH, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"\n✅ Resultados salvos em: {RESULTS_PATH}")
        
        # Gerar gráficos
        print("\n[Gerando gráficos...]")
        generate_charts(results)
        
        # Resumo
        print("\n" + "=" * 70)
        print("RESUMO DO BENCHMARK")
        print("=" * 70)
        for r in results:
            print(f"{r['method']:25} → {r['elapsed_s']:8}s | {r['memory_mb']:8}MB")
        print("=" * 70)
    else:
        print("\n❌ Nenhuma medição foi concluída com sucesso")


if __name__ == '__main__':
    main()
