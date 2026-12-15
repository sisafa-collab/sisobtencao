from datetime import date, timedelta
import time
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="SISOBTENÇÃO — UG 787700", layout="wide")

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


@st.cache_data(ttl=21600, show_spinner="Sincronizando bases da UG 787700 no Compras.gov.br...")
def carregar_todas_bases(uasg: str, anos_historico: int = 2):
    hoje = date.today()
    data_ini = date(hoje.year - anos_historico + 1, 1, 1)

    # 1. Contratações PNCP (Lei 14.133/2021)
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

    # 2. Módulo Legado (Licitações - janelas de até 365 dias)
    lista_legado = []
    for ini_j, fim_j in fatiar_anos(data_ini, hoje, max_dias=364):
        itens = consultar_paginas(
            "/modulo-legado/1_consultarLicitacao",
            {
                "uasg": int(uasg),
                "data_publicacao_inicial": ini_j.strftime("%Y-%m-%d"),
                "data_publicacao_final": fim_j.strftime("%Y-%m-%d"),
            },
        )
        lista_legado.extend(itens)

    # 3. Contratos da UG
    lista_contratos = consultar_paginas(
        "/modulo-contratos/1_consultarContratos",
        {
            "codigoUnidadeGestora": int(uasg),
            "dataVigenciaInicialMin": data_ini.strftime("%Y-%m-%d"),
            "dataVigenciaInicialMax": hoje.strftime("%Y-%m-%d"),
        },
    )

    df_pncp = pd.DataFrame(lista_pncp)
    df_legado = pd.DataFrame(lista_legado)
    df_contratos = pd.DataFrame(lista_contratos)
    ultima_sync = pd.Timestamp.now(tz="America/Sao_Paulo").strftime("%d/%m/%Y %H:%M")

    return df_pncp, df_legado, df_contratos, ultima_sync


# --- BARRA LATERAL (CONTROLE DE CACHE E FILTROS) ---
with st.sidebar:
    st.header("⚙️ Painel de Controle")
    anos = st.selectbox("Janela histórica", [1, 2, 3], index=1, format_func=lambda x: f"Últimos {x} ano(s)")

    if st.button("🔄 Atualizar dados da API agora", use_container_width=True):
        carregar_todas_bases.clear()
        st.rerun()

# --- CARGA AUTOMÁTICA (SEM PRECISAR CLICAR EM BUSCAR) ---
df_pncp, df_legado, df_contratos, ultima_sync = carregar_todas_bases(UASG_PADRAO, anos)

st.title(f"📊 Painel de Obtenção e Contratos — UG {UASG_PADRAO}")
st.caption(f"Base sincronizada automaticamente em: **{ultima_sync}** (Cache ativo por 6h)")

# --- DASHBOARD AUTOMÁTICO ---
c1, c2, c3, c4 = st.columns(4)
c1.metric("Contratações PNCP (14.133)", len(df_pncp))
c2.metric("Licitações (Legado)", len(df_legado))
c3.metric("Contratos Vigentes/Período", len(df_contratos))

vol_homologado = pd.to_numeric(df_pncp.get("valorTotalHomologado", 0), errors="coerce").sum() if not df_pncp.empty else 0.0
c4.metric("Homologado PNCP", f"R$ {vol_homologado:,.2f}")

aba_pncp, aba_legado, aba_contratos = st.tabs([
    "🏛️ Contratações PNCP (14.133)",
    "📁 Licitações (Legado)",
    "📑 Contratos",
])

with aba_pncp:
    if not df_pncp.empty:
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            st.subheader("Processos por Modalidade")
            st.bar_chart(df_pncp["modalidadeNome"].value_counts())
        with col_g2:
            st.subheader("Processos por Situação")
            st.bar_chart(df_pncp["situacaoCompraNomePncp"].value_counts())

        st.dataframe(df_pncp, use_container_width=True, hide_index=True)
    else:
        st.info("Nenhuma contratação PNCP encontrada no período.")

with aba_legado:
    if not df_legado.empty:
        st.dataframe(df_legado, use_container_width=True, hide_index=True)
    else:
        st.info("Nenhuma licitação no módulo legado para o período.")

with aba_contratos:
    if not df_contratos.empty:
        st.dataframe(df_contratos, use_container_width=True, hide_index=True)
    else:
        st.info("Nenhum contrato encontrado para o período.")