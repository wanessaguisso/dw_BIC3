from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st
import pandas as pd
import time
import numpy as np
from etl.connection import get_engine
import datetime

st.set_page_config(page_title="Dashboard DW - COVID-19 (ES)", layout="wide")

@st.cache_data(ttl=3600)
def run_query(sql):
    """Executa query ao DW com cache (1 hora) e timing."""
    engine = get_engine()
    start = time.time()
    df = pd.read_sql_query(sql, engine)
    elapsed = time.time() - start
    return df, elapsed

# ============================================================================
# SEÇÃO: KPIs PRINCIPAIS (TOPO DO DASHBOARD)
# ============================================================================

st.title("📊 Dashboard DW — COVID-19 (Espírito Santo)")
st.markdown("""
Dashboard interativo alimentado diretamente pelo **Data Warehouse PostgreSQL**.  
Mostra análises completas com performance otimizada via cache.
""")

try:
    # Carregar KPIs principais
    total_notif, _ = run_query("SELECT COUNT(*) AS total FROM dw.fato_notificacao_covid;")
    total_val = int(total_notif['total'].iloc[0])
    
    taxa_confirmacao, _ = run_query(
        "SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE flag_confirmado = 1) / NULLIF(COUNT(*),0), 2) AS taxa "
        "FROM dw.fato_notificacao_covid;"
    )
    taxa_conf = float(taxa_confirmacao['taxa'].iloc[0]) if taxa_confirmacao['taxa'].iloc[0] else 0
    
    taxa_obito, _ = run_query(
        "SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE flag_obito_covid = 1) / NULLIF(COUNT(*),0), 2) AS taxa "
        "FROM dw.fato_notificacao_covid;"
    )
    taxa_obt = float(taxa_obito['taxa'].iloc[0]) if taxa_obito['taxa'].iloc[0] else 0
    
    idade_media, _ = run_query(
        "SELECT ROUND(AVG(idade_anos), 1) AS media FROM dw.fato_notificacao_covid WHERE idade_anos > 0;"
    )
    idade_med = float(idade_media['media'].iloc[0]) if idade_media['media'].iloc[0] else 0
    
    # Exibir KPIs em layout de cards
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric(
            label="📈 Total de Notificações",
            value=f"{total_val:,}",
            delta="COVID-19 (ES)"
        )
    
    with col2:
        st.metric(
            label="✔️ Taxa de Confirmação",
            value=f"{taxa_conf:.1f}%",
            delta="Dos casos"
        )
    
    with col3:
        st.metric(
            label="⚠️ Taxa de Óbito",
            value=f"{taxa_obt:.1f}%",
            delta="Letalidade"
        )
    
    with col4:
        st.metric(
            label="👤 Idade Média",
            value=f"{idade_med:.0f} anos",
            delta="Pacientes"
        )

except Exception as e:
    st.warning(f"⚠️ Erro ao carregar KPIs: {e}")

st.markdown("---")

# ============================================================================
# SEÇÃO: ANÁLISES ORGANIZADAS POR ABAS
# ============================================================================

tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
    "📊 Amostra de Dados",
    "🏆 Top 20 Municípios",
    "📈 Evolução Temporal",
    "🎯 Perfil e Evolução",
    "🔬 Testes Realizados",
    "🏥 Indicadores Clínicos",
    "🔍 Exploração"
])

# ============================================================================
# ABA 1: AMOSTRA DE DADOS
# ============================================================================
with tab1:
    st.header("Amostra de Notificações")
    
    limit = st.slider("Quantos registros exibir?", 100, 5000, 1000, 100)
    
    if st.button("Carregar amostra", key="btn_amostra"):
        try:
            sql = (
                f"SELECT f.sk_data_notificacao, f.sk_data_cadastro, l.municipio, p.sexo, p.faixa_etaria, "
                f"c.classificacao, t.tipo_teste_rapido, f.flag_confirmado, f.flag_obito_covid, f.idade_anos "
                f"FROM dw.fato_notificacao_covid f "
                f"LEFT JOIN dw.dim_localidade l ON f.sk_local = l.sk_local "
                f"LEFT JOIN dw.dim_perfil_paciente p ON f.sk_perfil = p.sk_perfil "
                f"LEFT JOIN dw.dim_classificacao c ON f.sk_class = c.sk_class "
                f"LEFT JOIN dw.dim_teste t ON f.sk_teste = t.sk_teste "
                f"LIMIT {limit};"
            )
            df, elapsed = run_query(sql)
            st.success(f"✅ Amostra carregada em {elapsed:.2f}s — {len(df):,} linhas")
            st.dataframe(df, use_container_width=True)
        except Exception as e:
            st.error(f"❌ Erro: {e}")

# ============================================================================
# ABA 2: TOP MUNICÍPIOS
# ============================================================================
with tab2:
    st.header("Top 20 Municípios por Notificações")
    
    if st.button("Executar análise", key="btn_municipios"):
        try:
            sql = (
                "SELECT COALESCE(l.municipio, 'Desconhecido') AS municipio, COUNT(*) AS notificacoes "
                "FROM dw.fato_notificacao_covid f "
                "LEFT JOIN dw.dim_localidade l ON f.sk_local = l.sk_local "
                "GROUP BY municipio "
                "ORDER BY notificacoes DESC "
                "LIMIT 20;"
            )
            df, elapsed = run_query(sql)
            st.success(f"✅ Análise concluída em {elapsed:.2f}s")
            
            col1, col2 = st.columns([1.5, 1])
            
            with col1:
                st.bar_chart(df.set_index('municipio')['notificacoes'])
            
            with col2:
                st.dataframe(df, use_container_width=True)
        except Exception as e:
            st.error(f"❌ Erro: {e}")

# ============================================================================
# ABA 3: EVOLUÇÃO TEMPORAL (NOVA ANÁLISE)
# ============================================================================
with tab3:
    st.header("📈 Evolução Temporal de Notificações")
    
    if st.button("Gerar série temporal", key="btn_temporal"):
        try:
            sql = (
                "SELECT "
                "  EXTRACT(YEAR FROM TO_DATE(sk_data_notificacao::TEXT, 'YYYYMMDD')) AS ano, "
                "  EXTRACT(MONTH FROM TO_DATE(sk_data_notificacao::TEXT, 'YYYYMMDD')) AS mes, "
                "  COUNT(*) AS total "
                "FROM dw.fato_notificacao_covid "
                "WHERE sk_data_notificacao > 0 "
                "GROUP BY ano, mes "
                "ORDER BY ano, mes;"
            )
            df, elapsed = run_query(sql)
            st.success(f"✅ Série temporal gerada em {elapsed:.2f}s")
            
            if len(df) > 0:
                # Preparar dados para gráfico de linha
                df['periodo'] = df['ano'].astype(str) + '-' + df['mes'].astype(int).astype(str).str.zfill(2)
                df_sorted = df.sort_values('periodo')
                
                st.line_chart(df_sorted.set_index('periodo')['total'])
                
                st.markdown("**Interpretação:** Tendência de notificações ao longo do tempo.")
                st.dataframe(df_sorted[['ano', 'mes', 'total']], use_container_width=True)
            else:
                st.warning("⚠️ Nenhum dado temporal disponível")
        except Exception as e:
            st.error(f"❌ Erro na série temporal: {e}")

# ============================================================================
# ABA 4: PERFIL E EVOLUÇÃO CLÍNICA
# ============================================================================
with tab4:
    st.header("🎯 Distribuição por Perfil e Evolução")
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("Sexo", key="btn_sexo"):
            try:
                sql = (
                    "SELECT COALESCE(p.sexo, 'Desconhecido') AS sexo, COUNT(*) AS total "
                    "FROM dw.fato_notificacao_covid f "
                    "LEFT JOIN dw.dim_perfil_paciente p ON f.sk_perfil = p.sk_perfil "
                    "GROUP BY sexo ORDER BY total DESC;"
                )
                df, elapsed = run_query(sql)
                st.success(f"✅ Executado em {elapsed:.2f}s")
                st.pie_chart(df.set_index('sexo')['total'])
                st.dataframe(df, use_container_width=True)
            except Exception as e:
                st.error(f"❌ Erro: {e}")
    
    with col2:
        if st.button("Faixa Etária", key="btn_faixa"):
            try:
                sql = (
                    "SELECT COALESCE(p.faixa_etaria, 'Desconhecido') AS faixa, COUNT(*) AS total "
                    "FROM dw.fato_notificacao_covid f "
                    "LEFT JOIN dw.dim_perfil_paciente p ON f.sk_perfil = p.sk_perfil "
                    "GROUP BY faixa ORDER BY total DESC;"
                )
                df, elapsed = run_query(sql)
                st.success(f"✅ Executado em {elapsed:.2f}s")
                st.bar_chart(df.set_index('faixa')['total'])
                st.dataframe(df, use_container_width=True)
            except Exception as e:
                st.error(f"❌ Erro: {e}")

# ============================================================================
# ABA 5: TESTES REALIZADOS
# ============================================================================
with tab5:
    st.header("🔬 Testes Realizados")
    
    if st.button("Análise de testes", key="btn_testes"):
        try:
            sql = (
                "SELECT COALESCE(t.tipo_teste_rapido, 'Desconhecido') AS tipo_teste, COUNT(*) AS total "
                "FROM dw.fato_notificacao_covid f "
                "LEFT JOIN dw.dim_teste t ON f.sk_teste = t.sk_teste "
                "GROUP BY tipo_teste "
                "ORDER BY total DESC;"
            )
            df, elapsed = run_query(sql)
            st.success(f"✅ Análise concluída em {elapsed:.2f}s")
            
            st.bar_chart(df.set_index('tipo_teste')['total'])
            st.dataframe(df, use_container_width=True)
        except Exception as e:
            st.error(f"❌ Erro: {e}")

# ============================================================================
# ABA 6: INDICADORES CLÍNICOS (NOVA ANÁLISE)
# ============================================================================
with tab6:
    st.header("🏥 Indicadores Clínicos Agregados")
    
    if st.button("Carregar indicadores", key="btn_clinicos"):
        try:
            sql = (
                "SELECT "
                "  COUNT(*) AS total_notificacoes, "
                "  COUNT(FILTER (WHERE flag_confirmado = TRUE)) AS confirmados, "
                "  COUNT(FILTER (WHERE flag_obito_covid = TRUE)) AS obitos, "
                "  COUNT(FILTER (WHERE flag_internado = TRUE)) AS internados, "
                "  COUNT(FILTER (WHERE flag_cura = TRUE)) AS curados, "
                "  ROUND(AVG(CASE WHEN dias_notif_encerramento > 0 THEN dias_notif_encerramento ELSE NULL END), 1) AS dias_media_encerramento "
                "FROM dw.fato_notificacao_covid;"
            )
            df, elapsed = run_query(sql)
            st.success(f"✅ Indicadores carregados em {elapsed:.2f}s")
            
            ind = df.iloc[0]
            
            col1, col2, col3 = st.columns(3)
            
            with col1:
                st.metric("Confirmados", f"{int(ind['confirmados']):,}")
                st.metric("Internados", f"{int(ind['internados']):,}")
            
            with col2:
                st.metric("Óbitos", f"{int(ind['obitos']):,}")
                st.metric("Curados", f"{int(ind['curados']):,}")
            
            with col3:
                st.metric("Dias Médios até Encerramento", f"{float(ind['dias_media_encerramento']):.0f}")
            
            st.dataframe(df, use_container_width=True)
        except Exception as e:
            st.error(f"❌ Erro: {e}")

# ============================================================================
# ABA 7: EXPLORAÇÃO CUSTOMIZADA
# ============================================================================
with tab7:
    st.header("🔍 Exploração Livre — SQL Customizado")
    
    st.warning("⚠️ Use com cuidado — execute apenas queries SELECT")
    
    custom_sql = st.text_area(
        "Digite sua query SQL (SELECT apenas):",
        value="SELECT * FROM dw.fato_notificacao_covid LIMIT 10;",
        height=150
    )
    
    if st.button("Executar query customizada", key="btn_custom"):
        try:
            if custom_sql.strip().upper().startswith("SELECT"):
                df, elapsed = run_query(custom_sql)
                st.success(f"✅ Query executada em {elapsed:.2f}s — {len(df):,} linhas")
                st.dataframe(df, use_container_width=True)
            else:
                st.error("❌ Apenas queries SELECT são permitidas")
        except Exception as e:
            st.error(f"❌ Erro ao executar: {e}")

# ============================================================================
# RODAPÉ
# ============================================================================
st.markdown("---")
st.markdown("""
### 📚 Informações

- **Fonte de Dados:** PostgreSQL Data Warehouse (Aiven Cloud)
- **Cache:** 1 hora (TTL = 3600s)
- **Última Atualização:** Dashboard carregado em tempo real
- **Comparação:** Use `streamlit run app/streamlit_csv.py` para versão CSV

**Desenvolvido para C3 — Sistemas de Informação em Big Data**
""")
