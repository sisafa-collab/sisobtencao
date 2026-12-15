from datetime import date, timedelta
import time
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import streamlit as st

st.set_page_config(
    page_title="SISOBTENÇÃO — HOSPITAL NAVAL DE BRASÍLIA - EM ANDAMENTO",
    layout="wide",
)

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

# Exatamente as 20 colunas solicitadas para Contratações
COLUNAS_CONTRATACOES = [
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

# Colunas principais dos itens (Seção 10.6 do Manual v2.0)
COLUNAS_ITENS = [
    "idCompra",
    "idContratacaoPNCP",
    "numeroItemCompra",
    "materialOuServicoNome",
    "codItemCatalogo",
    "descricaoResumida",
    "unidadeMedida",
    "situacaoCompraItemNome",
    "quantidade",
    "valorUnitarioEstimado",
    "valorTotal",
    "temResultado",
    "codFornecedor",
    "nomeFornecedor",
    "quantidadeResultado",
    "valorUnitarioResultado",
    "valorTotalResultado",
    "dataResultado",
]


def criar_sessao_http() -> requests.Session:
    sessao = requests.Session()
    estrategia_retry = Retry(
        total=3,
        connect=3,
        read=3,
        backoff_factor=1.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adaptador = HTTPAdapter(max_retries=estrategia_retry)
    sessao.mount("https://", adaptador)
    sessao.mount("http://", adaptador)
    return sessao


def fatiar_periodos(inicio: date, fim: date, max_dias: int = 180):
    janelas = []
    atual = inicio
    while atual <= fim:
        limite = min(atual + timedelta(days=max_dias), fim)
        janelas.append((atual, limite))
        atual = limite + timedelta(days=1)
    return janelas


def consultar_paginas(
    sessao: requests.Session,
    endpoint: str,
    params_base: dict,
    tamanho_pagina: int = 250,
) -> tuple[list, int, str | None]:
    registros = []
    pagina = 1
    headers = {"accept": "*/*"}
    ultimo_status = 200
    erro_msg = None

    while True:
        params = {**params_base, "pagina": pagina, "tamanhoPagina": tamanho_pagina}
        try:
            resp = sessao.get(
                f"{BASE_URL}{endpoint}",
                params=params,
                headers=headers,
                timeout=(10, 60),  # 10s para conectar, 60s para ler
            )
            ultimo_status = resp.status_code
            if resp.status_code != 200:
                erro_msg = f"HTTP {resp.status_code} em {endpoint}"
                break

            payload = resp.json()
            lote = payload.get("resultado", [])
            if not lote:
                break

            registros.extend(lote)
            if payload.get("paginasRestantes", 0) <= 0:
                break

            pagina += 1
            time.sleep(0.2)

        except requests.exceptions.RequestException as exc:
            ultimo_status = 504
            erro_msg = f"Instabilidade/Timeout em {endpoint}: {type(exc).__name__}"
            break

    return registros, ultimo_status, erro_msg


@st.cache_data(ttl=21600, show_spinner="Sincronizando contratações e itens da UG 787700...")
def carregar_bases_completas(uasg: str, anos_historico: int = 2):
    hoje = date.today()
    data_ini = date(hoje.year - anos_historico + 1, 1, 1)
    dt_ini_str = data_ini.strftime("%Y-%m-%d")
    dt_fim_str = hoje.strftime("%Y-%m-%d")

    sessao = criar_sessao_http()
    avisos = []

    # 1. Contratações PNCP (Seção 10.5)
    lista_pncp = []
    for cod_mod, nome_mod in MODALIDADES_PNCP.items():
        itens, _, err = consultar_paginas(
            sessao,
            "/modulo-contratacoes/1_consultarContratacoes_PNCP_14133",
            {
                "unidadeOrgaoCodigoUnidade": str(uasg),
                "dataPublicacaoPncpInicial": dt_ini_str,
                "dataPublicacaoPncpFinal": dt_fim_str,
                "codigoModalidade": cod_mod,
            },
            tamanho_pagina=500,
        )
        lista_pncp.extend(itens)
        if err:
            avisos.append(f"Modalidade {nome_mod}: {err}")

    # 2. Itens das Contratações PNCP (Seção 10.6) — fatiado em semestres para evitar timeout
    lista_itens = []
    janelas_itens = fatiar_periodos(data_ini, hoje, max_dias=180)

    for ini_j, fim_j in janelas_itens:
        params_janela = {
            "unidadeOrgaoCodigoUnidade": int(uasg),
            "dataInclusaoPncpInicial": ini_j.strftime("%Y-%m-%d"),
            "dataInclusaoPncpFinal": fim_j.strftime("%Y-%m-%d"),
        }
        lote_j, status_j, err_j = consultar_paginas(
            sessao,
            "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133",
            params_janela,
            tamanho_pagina=200,
        )

        # Fallback caso a API exija materialOuServico ('M' e 'S')
        if status_j == 400 and not lote_j:
            for tipo in ["M", "S"]:
                lote_tipo, _, err_t = consultar_paginas(
                    sessao,
                    "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133",
                    {**params_janela, "materialOuServico": tipo},
                    tamanho_pagina=200,
                )
                lista_itens.extend(lote_tipo)
                if err_t:
                    avisos.append(err_t)
        else:
            lista_itens.extend(lote_j)
            if err_j:
                avisos.append(f"Itens ({ini_j} a {fim_j}): {err_j}")

    # Montagem do DataFrame de Contratações (mantendo idCompra internamente para cruzamento)
    cols_internas_cont = ["idCompra"] + COLUNAS_CONTRATACOES
    if lista_pncp:
        df_c = pd.DataFrame(lista_pncp).drop_duplicates(subset=["idCompra"], keep="last")
        for col in cols_internas_cont:
            if col not in df_c.columns:
                df_c[col] = None
        df_c = df_c[cols_internas_cont].copy()
        df_c["anoCompraPncp"] = pd.to_numeric(df_c["anoCompraPncp"], errors="coerce").astype("Int64")
        df_c["valorTotalEstimado_num"] = pd.to_numeric(df_c["valorTotalEstimado"], errors="coerce")
        df_c["valorTotalHomologado_num"] = pd.to_numeric(df_c["valorTotalHomologado"], errors="coerce")
    else:
        df_c = pd.DataFrame(columns=cols_internas_cont)

    # Montagem do DataFrame de Itens
    if lista_itens:
        df_i = pd.DataFrame(lista_itens)
        if "idCompraItem" in df_i.columns:
            df_i = df_i.drop_duplicates(subset=["idCompraItem"], keep="last")
        elif {"idCompra", "numeroItemCompra"}.issubset(df_i.columns):
            df_i = df_i.drop_duplicates(subset=["idCompra", "numeroItemCompra"], keep="last")

        for col in COLUNAS_ITENS:
            if col not in df_i.columns:
                df_i[col] = None
        df_i = df_i[COLUNAS_ITENS].copy()
        for col_num in [
            "quantidade",
            "valorUnitarioEstimado",
            "valorTotal",
            "quantidadeResultado",
            "valorUnitarioResultado",
            "valorTotalResultado",
        ]:
            df_i[col_num] = pd.to_numeric(df_i[col_num], errors="coerce")
    else:
        df_i = pd.DataFrame(columns=COLUNAS_ITENS)

    ultima_sync = pd.Timestamp.now(tz="America/Sao_Paulo").strftime("%d/%m/%Y %H:%M")
    return df_c, df_i, ultima_sync, avisos


# --- BARRA LATERAL ---
with st.sidebar:
    st.header("⚙️ Configurações")
    anos = st.selectbox(
        "Período de consulta",
        [1, 2, 3],
        index=0,  # Começa com 1 ano (ano corrente) para carga ainda mais rápida
        format_func=lambda x: f"Últimos {x} ano(s)",
    )

    if st.button("🔄 Atualizar base agora", use_container_width=True):
        carregar_bases_completas.clear()
        st.rerun()

# --- CARGA AUTOMÁTICA ---
df, df_itens, ultima_sync, avisos_sync = carregar_bases_completas(UASG_PADRAO, anos)

st.title(f"📊 SISOBTENÇÃO — HOSPITAL NAVAL DE BRASÍLIA (UG {UASG_PADRAO})")
if ultima_sync:
    st.caption(f"Base sincronizada automaticamente em: **{ultima_sync}** (Cache ativo por 6h)")

if avisos_sync:
    with st.expander("⚠️ Avisos da última sincronização com o Compras.gov.br", expanded=False):
        for av in set(avisos_sync):
            st.warning(av)

if df.empty:
    st.warning("Nenhuma contratação encontrada para a UG e período selecionados.")
    st.stop()

# Cruzamento de metadados da contratação (processo/modalidade) para enriquecer a tabela de itens
if not df_itens.empty:
    mapa_proc = df[["idCompra", "processo", "modalidadeNome", "numeroControlePNCP"]].drop_duplicates("idCompra")
    df_itens_enriq = df_itens.merge(mapa_proc, on="idCompra", how="left")
else:
    df_itens_enriq = df_itens.copy()

# Classificação das Dispensas com Disputa
cond_aviso = (
    df["tipoInstrumentoConvocatorioNome"].fillna("").astype(str).str.strip().str.casefold()
    == "aviso de contratação direta"
)
cond_disputa = (
    df["modoDisputaNomePncp"].fillna("").astype(str).str.strip().str.casefold()
    == "dispensa com disputa"
)
df_disp = df[cond_aviso & cond_disputa].copy()
if not df_disp.empty:
    df_disp["Status_Disputa"] = df_disp["valorTotalHomologado_num"].apply(
        lambda v: "🟢 Encerrada" if pd.notna(v) else "🟡 Em andamento"
    )

# ==============================================================================
# ABAS DO SISTEMA
# ==============================================================================
aba_dispensas, aba_itens, aba_geral = st.tabs([
    f"⚡ Dispensas c/ Disputa ({len(df_disp)})",
    f"📦 Itens e Vencedores ({len(df_itens_enriq)})",
    f"🏛️ Contratações ({len(df)})",
])

# ------------------------------------------------------------------------------
# ABA 1: DASHBOARD DE DISPENSAS COM DISPUTA + DETALHE DOS ITENS DA DISPENSA
# ------------------------------------------------------------------------------
with aba_dispensas:
    st.subheader("Aviso de Contratação Direta — Dispensa Com Disputa")

    if df_disp.empty:
        st.info("Nenhuma dispensa com disputa encontrada no período.")
    else:
        df_and = df_disp[df_disp["Status_Disputa"] == "🟡 Em andamento"]
        df_enc = df_disp[df_disp["Status_Disputa"] == "🟢 Encerrada"]

        est_and = df_and["valorTotalEstimado_num"].sum(min_count=1)
        hom_enc = df_enc["valorTotalHomologado_num"].sum(min_count=1)

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Total c/ Disputa", len(df_disp))
        k2.metric("🟡 Em Andamento", len(df_and))
        k3.metric("🟢 Encerradas", len(df_enc))
        k4.metric("Estimado (Em Andamento)", f"R$ {0.0 if pd.isna(est_and) else est_and:,.2f}")
        k5.metric("Homologado (Encerradas)", f"R$ {0.0 if pd.isna(hom_enc) else hom_enc:,.2f}")

        st.divider()

        filtro_st = st.radio("Filtrar dispensas:", ["Todos", "🟡 Em andamento", "🟢 Encerrada"], horizontal=True)
        df_disp_view = df_disp if filtro_st == "Todos" else df_disp[df_disp["Status_Disputa"] == filtro_st]

        st.dataframe(
            df_disp_view[["Status_Disputa"] + COLUNAS_CONTRATACOES],
            use_container_width=True,
            hide_index=True,
        )

        # Inspeção rápida dos itens de uma dispensa selecionada
        st.markdown("#### 🔍 Consultar itens e vencedor de uma Dispensa específica")
        opcoes_disp = {
            f"{row['processo']} | {row['numeroControlePNCP']} ({row['Status_Disputa']})": row["idCompra"]
            for _, row in df_disp_view.iterrows()
        }
        if opcoes_disp and not df_itens_enriq.empty:
            escolha = st.selectbox("Selecione o processo:", list(opcoes_disp.keys()))
            id_escolhido = opcoes_disp[escolha]
            itens_da_disp = df_itens_enriq[df_itens_enriq["idCompra"] == id_escolhido]
            if not itens_da_disp.empty:
                st.dataframe(itens_da_disp, use_container_width=True, hide_index=True)
            else:
                st.caption("Nenhum item retornado para esta compra no período de inclusão consultado.")

# ------------------------------------------------------------------------------
# ABA 2: DASHBOARD GERAL DE ITENS, VALORES ESTIMADOS E EMPRESAS VENCEDORAS
# ------------------------------------------------------------------------------
with aba_itens:
    st.subheader("Itens Licitados, Valores Homologados e Fornecedores Vencedores")

    if df_itens_enriq.empty:
        st.warning("Nenhum item retornado pelo endpoint 10.6 para o período selecionado.")
    else:
        tot_est_itens = df_itens_enriq["valorTotal"].sum(min_count=1)
        tot_hom_itens = df_itens_enriq["valorTotalResultado"].sum(min_count=1)
        tot_est_itens = 0.0 if pd.isna(tot_est_itens) else tot_est_itens
        tot_hom_itens = 0.0 if pd.isna(tot_hom_itens) else tot_hom_itens

        itens_com_res = df_itens_enriq[df_itens_enriq["valorTotalResultado"].notna()]
        economia = (itens_com_res["valorTotal"].fillna(0) - itens_com_res["valorTotalResultado"].fillna(0)).sum()

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total de Itens", len(df_itens_enriq))
        m2.metric("Itens Adjudicados/Homologados", len(itens_com_res))
        m3.metric("Total Homologado (Itens)", f"R$ {tot_hom_itens:,.2f}")
        m4.metric("Economia vs. Estimado", f"R$ {economia:,.2f}")

        st.divider()

        col_f1, col_f2 = st.columns(2)
        forn_filtro = col_f1.text_input("Filtrar por Empresa Vencedora ou CNPJ:")
        item_filtro = col_f2.text_input("Filtrar por Descrição do Item, Processo ou CATMAT/CATSER:")

        df_itens_view = df_itens_enriq.copy()
        if forn_filtro:
            mask_forn = (
                df_itens_view["nomeFornecedor"].fillna("").str.contains(forn_filtro, case=False)
                | df_itens_view["codFornecedor"].fillna("").str.contains(forn_filtro, case=False)
            )
            df_itens_view = df_itens_view[mask_forn]

        if item_filtro:
            mask_item = (
                df_itens_view["descricaoResumida"].fillna("").str.contains(item_filtro, case=False)
                | df_itens_view["processo"].fillna("").str.contains(item_filtro, case=False)
                | df_itens_view["codItemCatalogo"].astype(str).str.contains(item_filtro, case=False)
            )
            df_itens_view = df_itens_view[mask_item]

        cols_exibir_itens = [
            "processo",
            "modalidadeNome",
            "numeroItemCompra",
            "materialOuServicoNome",
            "codItemCatalogo",
            "descricaoResumida",
            "unidadeMedida",
            "quantidade",
            "valorUnitarioEstimado",
            "valorTotal",
            "situacaoCompraItemNome",
            "codFornecedor",
            "nomeFornecedor",
            "quantidadeResultado",
            "valorUnitarioResultado",
            "valorTotalResultado",
            "dataResultado",
            "numeroControlePNCP",
        ]
        st.dataframe(df_itens_view[cols_exibir_itens], use_container_width=True, hide_index=True)

        csv_itens = df_itens_view[cols_exibir_itens].to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
        st.download_button(
            "📥 Baixar Planilha de Itens e Vencedores (CSV)",
            data=csv_itens,
            file_name=f"itens_vencedores_ug_{UASG_PADRAO}.csv",
            mime="text/csv",
        )

# ------------------------------------------------------------------------------
# ABA 3: TODAS AS CONTRATAÇÕES (APENAS AS 20 COLUNAS)
# ------------------------------------------------------------------------------
with aba_geral:
    st.subheader("Base Consolidada de Contratações (20 Colunas)")
    st.dataframe(df[COLUNAS_CONTRATACOES], use_container_width=True, hide_index=True)

    csv_geral = df[COLUNAS_CONTRATACOES].to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        "📥 Baixar Base de Contratações (CSV)",
        data=csv_geral,
        file_name=f"contratacoes_ug_{UASG_PADRAO}.csv",
        mime="text/csv",
    )