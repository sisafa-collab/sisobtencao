from datetime import date, timedelta
import time
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="SISOBTENÇÃO — HOSPITAL NAVAL DE BRASÍLIA - EM ANDAMENTO", layout="wide")

BASE_URL = "https://dadosabertos.compras.gov.br"
UASG_PADRAO = "787700"

# Modalidades principais da Seção 10.1 do Manual v2.0
MODALIDADES_PNCP = {
    5: "Pregão",
    6: "Dispensa de Licitação",
    7: "Inexigibilidade",
    3: "Concorrência",
    12: "Credenciamento",
}

# Exatamente as 20 colunas solicitadas
COLUNAS_DESEJADAS = [
    "numeroControlePNCP",
    "anoCompraPncp",
    "modalidadeNome",
    "srp",
    "amparoLegalNome",
    "amparoLegalDescricao",
    "informacaoComplementar",
    "processo",
    "objetoCompra",
    "existeResultado",
    "situacaoCompraNomePncp",
    "tipoInstrumentoConvocatorioNome",
    "modoDisputaNomePncp",
    "valorTotalEstimado",
    "valorTotalHomologado",
    "dataInclusaoPncp",
    "dataAtualizacaoPncp",
    "dataPublicacaoPncp",
    "dataAberturaPropostaPncp",
    "dataEncerramentoPropostaPncp",
]

def fatiar_anos(inicio: date, fim: date, max_dias: int = 364):
    janelas = []
    atual = inicio
    while atual <= fim:
        limite = min(atual + timedelta(days=max_dias), fim)
        janelas.append((atual, limite))
        atual = limite + timedelta(days=1)
    return janelas

def consultar_paginas(endpoint: str, params_base: dict) -> list:
    registros = []
    pagina = 1
    headers = {"accept": "*/*"}

    while True:
        params = {**params_base, "pagina": pagina, "tamanhoPagina": 500}
        resp = requests.get(f"{BASE_URL}{endpoint}", params=params, headers=headers, timeout=30)
        if resp.status_code != 200:
            break

        payload = resp.json()
        lote = payload.get("resultado", [])
        if not lote:
            break

        registros.extend(lote)
        if payload.get("paginasRestantes", 0) <= 0:
            break

        pagina += 1
        time.sleep(0.15)

    return registros


@st.cache_data(ttl=21600, show_spinner="Sincronizando contratações da UG 787700...")
def carregar_pncp_filtrado(uasg: str, anos_historico: int = 2):
    hoje = date.today()
    data_ini = date(hoje.year - anos_historico + 1, 1, 1)

    lista_pncp = []
    for cod_mod in MODALIDADES_PNCP.keys():
        itens = consultar_paginas(
            "/modulo-contratacoes/1_consultarContratacoes_PNCP_14133",
            {
                "unidadeOrgaoCodigoUnidade": str(uasg),
                "dataPublicacaoPncpInicial": data_ini.strftime("%Y-%m-%d"),
                "dataPublicacaoPncpFinal": hoje.strftime("%Y-%m-%d"),
                "codigoModalidade": cod_mod,
            },
        )
        lista_pncp.extend(itens)

    if not lista_pncp:
        return pd.DataFrame(columns=COLUNAS_DESEJADAS), ""

    df_bruto = pd.DataFrame(lista_pncp)

    # Garante todas as 20 colunas na ordem exata, mesmo se alguma vier ausente
    for col in COLUNAS_DESEJADAS:
        if col not in df_bruto.columns:
            df_bruto[col] = None

    df = df_bruto[COLUNAS_DESEJADAS].copy()

    # Limpeza de tipagem para exibição e cálculos
    df["anoCompraPncp"] = pd.to_numeric(df["anoCompraPncp"], errors="coerce").astype("Int64")
    df["valorTotalEstimado_num"] = pd.to_numeric(df["valorTotalEstimado"], errors="coerce")
    df["valorTotalHomologado_num"] = pd.to_numeric(df["valorTotalHomologado"], errors="coerce")

    ultima_sync = pd.Timestamp.now(tz="America/Sao_Paulo").strftime("%d/%m/%Y %H:%M")
    return df, ultima_sync


# --- BARRA LATERAL ---
with st.sidebar:
    st.header("⚙️ Configurações")
    anos = st.selectbox("Período de consulta", [1, 2, 3], index=1, format_func=lambda x: f"Últimos {x} ano(s)")

    if st.button("🔄 Atualizar base agora", use_container_width=True):
        carregar_pncp_filtrado.clear()
        st.rerun()

# --- CARGA AUTOMÁTICA ---
df, ultima_sync = carregar_pncp_filtrado(UASG_PADRAO, anos)

st.title(f"📊 SISOBTENÇÃO — UG {UASG_PADRAO}")
if ultima_sync:
    st.caption(f"Base sincronizada automaticamente em: **{ultima_sync}** (Cache ativo por 6h)")

if df.empty:
    st.warning("Nenhum registro encontrado para a UG e período selecionados.")
    st.stop()

# ==============================================================================
# CLASSIFICAÇÃO DAS DISPENSAS (REGRA DE NEGÓCIO)
# ==============================================================================
cond_aviso_direto = (
    df["tipoInstrumentoConvocatorioNome"].fillna("").astype(str).str.strip().str.casefold()
    == "aviso de contratação direta"
)
cond_dispensa_disputa = (
    df["modoDisputaNomePncp"].fillna("").astype(str).str.strip().str.casefold()
    == "dispensa com disputa"
)

df_dispensas_disputa = df[cond_aviso_direto & cond_dispensa_disputa].copy()

if not df_dispensas_disputa.empty:
    # None / NaN -> Em andamento | Valor preenchido -> Encerrada
    df_dispensas_disputa["Status_Disputa"] = df_dispensas_disputa["valorTotalHomologado_num"].apply(
        lambda v: "🟢 Encerrada" if pd.notna(v) else "🟡 Em andamento"
    )

# ==============================================================================
# ABAS DO SISTEMA
# ==============================================================================
aba_dispensas, aba_geral = st.tabs([
    f"⚡ Dashboard de Dispensas ({len(df_dispensas_disputa)})",
    f"🏛️ Todas as Contratações ({len(df)})",
])

# ------------------------------------------------------------------------------
# ABA 1: DASHBOARD ESPECÍFICO DE DISPENSAS COM DISPUTA
# ------------------------------------------------------------------------------
with aba_dispensas:
    st.subheader("Aviso de Contratação Direta — Dispensa Com Disputa")

    if df_dispensas_disputa.empty:
        st.info("Nenhuma dispensa com disputa ('Aviso de Contratação Direta' + 'Dispensa Com Disputa') encontrada no período.")
    else:
        df_andamento = df_dispensas_disputa[df_dispensas_disputa["Status_Disputa"] == "🟡 Em andamento"].copy()
        df_encerradas = df_dispensas_disputa[df_dispensas_disputa["Status_Disputa"] == "🟢 Encerrada"].copy()

        est_andamento = df_andamento["valorTotalEstimado_num"].sum(min_count=1)
        est_andamento = 0.0 if pd.isna(est_andamento) else est_andamento

        hom_encerradas = df_encerradas["valorTotalHomologado_num"].sum(min_count=1)
        hom_encerradas = 0.0 if pd.isna(hom_encerradas) else hom_encerradas

        # KPIs Principais
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Total c/ Disputa", len(df_dispensas_disputa))
        k2.metric("🟡 Em Andamento", len(df_andamento))
        k3.metric("🟢 Encerradas", len(df_encerradas))
        k4.metric("Estimado (Em Andamento)", f"R$ {est_andamento:,.2f}")
        k5.metric("Homologado (Encerradas)", f"R$ {hom_encerradas:,.2f}")

        st.divider()

        # Gráficos Automáticos
        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**Status das Disputas (Andamento vs. Encerradas)**")
            st.bar_chart(df_dispensas_disputa["Status_Disputa"].value_counts())
        with g2:
            st.markdown("**Situação Oficial no PNCP**")
            st.bar_chart(df_dispensas_disputa["situacaoCompraNomePncp"].value_counts())

        st.divider()

        # Filtro rápido por status
        filtro_status = st.radio(
            "Exibir processos:",
            ["Todos", "🟡 Em andamento", "🟢 Encerrada"],
            horizontal=True,
        )

        df_disp_exibir = df_dispensas_disputa.copy()
        if filtro_status != "Todos":
            df_disp_exibir = df_disp_exibir[df_disp_exibir["Status_Disputa"] == filtro_status]

        colunas_tabela_disp = ["Status_Disputa"] + COLUNAS_DESEJADAS
        st.dataframe(
            df_disp_exibir[colunas_tabela_disp],
            use_container_width=True,
            hide_index=True,
        )

        csv_disp = df_disp_exibir[colunas_tabela_disp].to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
        st.download_button(
            "📥 Baixar Dispensas com Disputa (CSV)",
            data=csv_disp,
            file_name=f"dispensas_disputa_ug_{UASG_PADRAO}.csv",
            mime="text/csv",
        )

# ------------------------------------------------------------------------------
# ABA 2: VISÃO GERAL (APENAS AS 20 COLUNAS)
# ------------------------------------------------------------------------------
with aba_geral:
    st.subheader("Base Consolidada (20 Colunas Selecionadas)")

    col_f1, col_f2 = st.columns([1, 2])
    mod_filtro = col_f1.multiselect(
        "Filtrar por Modalidade:",
        options=sorted(df["modalidadeNome"].dropna().unique()),
        default=[],
    )
    termo = col_f2.text_input("Buscar por Processo, Objeto ou Controle PNCP:")

    df_geral = df[COLUNAS_DESEJADAS].copy()
    if mod_filtro:
        df_geral = df_geral[df_geral["modalidadeNome"].isin(mod_filtro)]
    if termo:
        mask = df_geral.astype(str).apply(lambda c: c.str.contains(termo, case=False, na=False)).any(axis=1)
        df_geral = df_geral[mask]

    st.dataframe(df_geral, use_container_width=True, hide_index=True)

    csv_geral = df_geral.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        "📥 Baixar Base Geral (CSV)",
        data=csv_geral,
        file_name=f"contratacoes_ug_{UASG_PADRAO}.csv",
        mime="text/csv",
    )