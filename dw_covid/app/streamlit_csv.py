"""
streamlit_csv.py — Dashboard CSV para análise COVID-19 (Baseline)

Alternativa ao Data Warehouse que carrega dados diretamente de arquivo CSV
usando Pandas. Ideal para prototipagem rápida e comparação de performance.
"""
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
print(ROOT_DIR)

from etl import config
import streamlit as st
import pandas as pd
import numpy as np
import time
from etl import config

st.set_page_config(page_title="Dashboard CSV - COVID-19 (ES)", layout="wide")

@st.cache_resource(ttl=3600, max_entries=1)
def load_parquet(path):
    """Carrega Parquet com cache (1 hora).

    Usa cache_resource ao invés de cache_data para evitar MemoryError
    em DataFrames grandes (não serializa o objeto via pickle).
    """
    start = time.time()
    df = pd.read_parquet(path, engine='pyarrow')
    elapsed = time.time() - start
    return df, elapsed

# ============================================================================
# SEÇÃO: HEADER E KPIs
# ============================================================================

st.title("📊 Dashboard — COVID-19 (Espírito Santo)")
st.markdown("""
Dashboard analítico de **leitura direta via Parquet** usando Pandas + PyArrow.  
Compare performance e funcionalidades com a versão **Data Warehouse**.
""")

# Carregar dados
df, load_time = load_parquet(config.PARQUET_PATH)

st.success(f"✅ Parquet carregado em {load_time:.3f}s — {len(df):,} registros")

# KPIs principais (baseado em colunas disponíveis)
col1, col2, col3, col4 = st.columns(4)

with col1:
    st.metric(
        label="📈 Total de Registros",
        value=f"{len(df):,}",
        delta="Carregados"
    )

with col2:
    st.metric(
        label="📋 Colunas",
        value=len(df.columns),
        delta="Atributos"
    )

with col3:
    mem_mb = df.memory_usage(deep=True).sum() / 1024**2
    st.metric(
        label="💾 Tamanho em Memória",
        value=f"{mem_mb:.1f} MB",
        delta="RAM"
    )

with col4:
    st.metric(
        label="⏱️ Tempo de Carga",
        value=f"{load_time*1000:.0f} ms",
        delta="Primeira vez"
    )

st.markdown("---")

# ============================================================================
# SEÇÃO: ABAS DE ANÁLISES
# ============================================================================

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Resumo Estatístico",
    "📈 Distribuições",
    "🎯 Análises Customizadas",
    "🔍 Exploração de Dados",
    "📋 Dados Brutos"
])

# ============================================================================
# ABA 1: RESUMO ESTATÍSTICO
# ============================================================================
with tab1:
    st.header("Resumo Estatístico dos Dados")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Colunas Numéricas")
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        if numeric_cols:
            st.dataframe(df[numeric_cols].describe(), width='stretch')
        else:
            st.info("Nenhuma coluna numérica encontrada")
    
    with col2:
        st.subheader("Colunas de Texto")
        text_cols = df.select_dtypes(include=['object', 'string']).columns.tolist()
        stats = []
        for col in text_cols[:10]:  # Limitar a 10 primeiras
            stats.append({
                'Coluna': col,
                'Únicos': df[col].nunique(),
                'Nulos': df[col].isnull().sum(),
                'Nulos %': f"{100 * df[col].isnull().sum() / len(df):.1f}%"
            })
        if stats:
            st.dataframe(pd.DataFrame(stats), width='stretch')

# ============================================================================
# ABA 2: DISTRIBUIÇÕES
# ============================================================================
with tab2:
    st.header("Distribuições por Coluna")
    
    col_select = st.selectbox(
        "Selecione uma coluna para visualizar distribuição:",
        df.columns,
        key="dist_col"
    )
    
    # Verificar se é numérico
    is_numeric = pd.api.types.is_numeric_dtype(df[col_select])

    if not is_numeric:
        # Texto: barras
        st.subheader(f"Distribuição de '{col_select}' (Top 15)")
        value_counts = df[col_select].value_counts().head(15)

        col1, col2 = st.columns([2, 1])

        with col1:
            st.bar_chart(value_counts)

        with col2:
            st.dataframe(value_counts, width='stretch')
    else:
        # Numérico: histograma
        st.subheader(f"Distribuição de '{col_select}' (Histograma)")

        non_null = df[col_select].dropna()
        if len(non_null) > 0:
            bins = st.slider("Número de bins:", 10, 100, 50)

            # Criar histograma com bar_chart
            hist, bin_edges = np.histogram(non_null, bins=bins)
            hist_df = pd.DataFrame({
                'Frequência': hist
            }, index=[f"{bin_edges[i]:.1f}" for i in range(len(hist))])
            st.bar_chart(hist_df)

            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("Média", f"{non_null.mean():.2f}")
            with col2:
                st.metric("Mediana", f"{non_null.median():.2f}")
            with col3:
                st.metric("Desvio Padrão", f"{non_null.std():.2f}")

# ============================================================================
# ABA 3: ANÁLISES CUSTOMIZADAS
# ============================================================================
with tab3:
    st.header("Análises Customizadas")
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("Análise: Colunas com Nulos", key="btn_nulos"):
            st.subheader("Colunas com Valores Faltantes")
            nulos = {
                col: {
                    'Nulos': df[col].isnull().sum(),
                    'Nulos %': f"{100 * df[col].isnull().sum() / len(df):.1f}%",
                    'Preenchidos': df[col].notna().sum()
                }
                for col in df.columns
                if df[col].isnull().sum() > 0
            }
            
            if nulos:
                nulos_df = pd.DataFrame(nulos).T
                st.dataframe(nulos_df.sort_values('Nulos', ascending=False), width='stretch')
            else:
                st.success("✅ Nenhum valor faltante encontrado!")
    
    with col2:
        if st.button("Análise: Distribuição por Tipo", key="btn_tipos"):
            st.subheader("Distribuição de Tipos de Dados")
            type_dist = df.dtypes.value_counts()
            
            col_type, col_count = st.columns(2)
            with col_type:
                st.write("**Tipos de Dados**")
                st.write(type_dist)
            with col_count:
                st.bar_chart(type_dist)
    
    st.markdown("---")
    
    # Análise de correlação (se houver colunas numéricas)
    if st.button("Análise: Correlação entre Variáveis", key="btn_corr"):
        st.subheader("Matriz de Correlação")
        numeric_df = df.select_dtypes(include=[np.number])
        
        if len(numeric_df.columns) > 1:
            corr_matrix = numeric_df.corr()
            st.dataframe(corr_matrix, width='stretch')
        else:
            st.warning("⚠️ Apenas 1 ou menos colunas numéricas — correlação não é calculável")

# ============================================================================
# ABA 4: EXPLORAÇÃO DE DADOS
# ============================================================================
with tab4:
    st.header("🔍 Exploração Livre de Dados")
    
    col1, col2 = st.columns([2, 1])
    
    with col1:
        search_col = st.selectbox("Coluna para filtro:", df.columns, key="search_col")
    
    with col2:
        is_numeric_col = pd.api.types.is_numeric_dtype(df[search_col])

        if not is_numeric_col:
            unique_vals = df[search_col].unique()
            search_val = st.selectbox(
                "Valor para filtrar:",
                unique_vals,
                key="search_val"
            )
        else:
            min_val = df[search_col].min()
            max_val = df[search_col].max()
            search_val = st.slider(
                f"Intervalo para {search_col}:",
                float(min_val),
                float(max_val),
                (float(min_val), float(max_val)),
                key="search_range"
            )

    if st.button("Filtrar dados", key="btn_filter"):
        is_numeric_col = pd.api.types.is_numeric_dtype(df[search_col])

        if not is_numeric_col:
            filtered = df[df[search_col] == search_val]
        else:
            filtered = df[(df[search_col] >= search_val[0]) & (df[search_col] <= search_val[1])]

        st.success(f"✅ {len(filtered):,} registros encontrados ({100*len(filtered)/len(df):.1f}%)")
        st.dataframe(filtered, width='stretch')

# ============================================================================
# ABA 5: DADOS BRUTOS
# ============================================================================
with tab5:
    st.header("Dados Brutos (Amostra)")
    
    col1, col2 = st.columns(2)
    
    with col1:
        limit = st.slider("Quantas linhas exibir?", 100, 5000, 1000, 100)
    
    with col2:
        if st.checkbox("Apenas colunas selecionadas"):
            cols_select = st.multiselect("Colunas:", df.columns, default=list(df.columns[:5]))
            st.dataframe(df[cols_select].head(limit), width='stretch')
        else:
            st.dataframe(df.head(limit), width='stretch')
    
    # Opção de download
    st.markdown("---")
    csv = df.to_csv(index=False, sep=';', encoding='utf-8')
    st.download_button(
        label="📥 Baixar CSV completo",
        data=csv,
        file_name="covid_dados_completos.csv",
        mime="text/csv"
    )

# ============================================================================
# RODAPÉ
# ============================================================================
st.markdown("---")
st.markdown("""
### ℹ️ Informações

- **Fonte:** Arquivo Parquet local carregado em memória via Pandas + PyArrow
- **Tipo:** Análise baseline sem indexação ou otimização
- **Performance:** Leitura única (~2-3s primeira vez), cache (TTL 1h)
- **Comparação:** Use `streamlit run app/streamlit_dw.py` para DW otimizado

**Desenvolvido para C3 — Sistemas de Informação em Big Data**
""")
