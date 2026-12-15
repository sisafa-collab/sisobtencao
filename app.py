from datetime import date, timedelta
import time
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import streamlit as st

st.set_page_config(
    page_title="SISOBTENÇÃO — HOSPITAL NAVAL DE BRASÍLIA",
    layout="wide",
)

BASE_URL = "https://dadosabertos.compras.gov.br"
UASG_PADRAO = "787700"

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

# Campos da Seção 10.6 (Itens das Contratações)
COLUNAS_ITENS_10_6 = [
    "idCompra",
    "idCompraItem",
    "idContratacaoPNCP",
    "numeroItemCompra",
    "numeroItemPncp",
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

# Campos da Seção 10.7 (Resultado Homologado dos Itens)
COLUNAS_RESULTADOS_10_7 = [
    "idCompra",
    "idCompraItem",
    "idContratacaoPNCP",
    "numeroItemPncp",
    "niFornecedor",
    "nomeRazaoSocialFornecedor",
    "porteFornecedorNome",
    "quantidadeHomologada",
    "valorUnitarioHomologado",
    "valorTotalHomologado",
    "percentualDesconto",
    "situacaoCompraItemResultadoNome",
    "dataResultadoPncp",
]


def criar_sessao_http(max_retries: int = 1) -> requests.Session:
    sessao = requests.Session()
    estrategia = Retry(
        total=max_retries,
        connect=max_retries,
        read=0,  # Não trava repetindo requisições lentas de leitura
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adaptador = HTTPAdapter(max_retries=estrategia)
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
    tamanho_pagina: int = 500,
    timeout_leitura: int = 25,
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
                timeout=(8, timeout_leitura),
            )
            ultimo_status = resp.status_code
            if resp.status_code != 200:
                erro_msg = f"HTTP {resp.status_code}"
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

        except requests.exceptions.RequestException as exc:
            ultimo_status = 504
            erro_msg = type(exc).__name__
            break

    return registros, ultimo_status, erro_msg


# ==============================================================================
# ETAPA 1 (RÁPIDA): CARGA DAS CONTRATAÇÕES (SEÇÃO 10.5)
# ==============================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def carregar_itens_por_compras(uasg: str, ids_compra: tuple[str, ...]):
    sessao = criar_sessao_http(max_retries=1)
    lista_itens = []
    lista_resultados = []
    avisos = []

    total = len(ids_compra)
    barra = st.progress(0, text=f"Consultando 0 de {total} contratação(ões)...")

    for idx, id_comp in enumerate(ids_compra, start=1):
        barra.progress(idx / total, text=f"Buscando itens e vencedor ({idx}/{total}) — Compra {id_comp}...")

        # 1. Itens da contratação específica (Seção 10.6)
        lote_it, status_it, err_it = consultar_paginas(
            sessao,
            "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133",
            {"idCompra": str(id_comp)},
            tamanho_pagina=500,
            timeout_leitura=20,
        )
        # Fallback caso o endpoint exija a UG junto com o idCompra
        if status_it == 400 and not lote_it:
            lote_it, _, err_it = consultar_paginas(
                sessao,
                "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133",
                {"idCompra": str(id_comp), "unidadeOrgaoCodigoUnidade": str(uasg)},
                tamanho_pagina=500,
                timeout_leitura=20,
            )

        lista_itens.extend(lote_it)
        if err_it:
            avisos.append(f"Itens [{id_comp}]: {err_it}")

        # 2. Resultado homologado / vencedor da contratação específica (Seção 10.7)
        lote_res, status_res, err_res = consultar_paginas(
            sessao,
            "/modulo-contratacoes/3_consultarResultadoItensContratacoes_PNCP_14133",
            {"idCompra": str(id_comp)},
            tamanho_pagina=500,
            timeout_leitura=20,
        )
        if status_res == 400 and not lote_res:
            lote_res, _, err_res = consultar_paginas(
                sessao,
                "/modulo-contratacoes/3_consultarResultadoItensContratacoes_PNCP_14133",
                {"idCompra": str(id_comp), "unidadeOrgaoCodigoUnidade": str(uasg)},
                tamanho_pagina=500,
                timeout_leitura=20,
            )

        lista_resultados.extend(lote_res)
        if err_res:
            avisos.append(f"Resultados [{id_comp}]: {err_res}")

        time.sleep(0.08)

    barra.empty()

    # Trata DataFrame 10.6 (Itens)
    if lista_itens:
        df_i = pd.DataFrame(lista_itens)
        if "idCompraItem" in df_i.columns and df_i["idCompraItem"].notna().any():
            df_i = df_i.drop_duplicates(subset=["idCompraItem"], keep="last")
        for col in COLUNAS_ITENS_10_6:
            if col not in df_i.columns:
                df_i[col] = None
        df_i = df_i[COLUNAS_ITENS_10_6].copy()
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
        df_i = pd.DataFrame(columns=COLUNAS_ITENS_10_6)

    # Trata DataFrame 10.7 (Resultados Homologados)
    if lista_resultados:
        df_r = pd.DataFrame(lista_resultados)
        if "idCompraItem" in df_r.columns and df_r["idCompraItem"].notna().any():
            df_r = df_r.drop_duplicates(subset=["idCompraItem"], keep="last")
        for col in COLUNAS_RESULTADOS_10_7:
            if col not in df_r.columns:
                df_r[col] = None
        df_r = df_r[COLUNAS_RESULTADOS_10_7].copy()
        for col_num in [
            "quantidadeHomologada",
            "valorUnitarioHomologado",
            "valorTotalHomologado",
            "percentualDesconto",
        ]:
            df_r[col_num] = pd.to_numeric(df_r[col_num], errors="coerce")
    else:
        df_r = pd.DataFrame(columns=COLUNAS_RESULTADOS_10_7)

    return df_i, df_r, avisos


# ==============================================================================
# ETAPA 2 (SOB DEMANDA): ITENS (10.6) E RESULTADOS/VENCEDORES (10.7)
# ==============================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def carregar_itens_e_resultados(uasg: str, anos_historico: int = 1):
    hoje = date.today()
    data_ini = date(hoje.year - anos_historico + 1, 1, 1)
    janelas = fatiar_periodos(data_ini, hoje, max_dias=180)

    sessao = criar_sessao_http(max_retries=1)
    lista_itens = []
    lista_resultados = []
    avisos = []

    barra = st.progress(0, text="Iniciando busca de itens e resultados...")
    total_etapas = len(janelas) * 2
    etapa_atual = 0

    for ini_j, fim_j in janelas:
        ini_str = ini_j.strftime("%Y-%m-%d")
        fim_str = fim_j.strftime("%Y-%m-%d")

        # Passo A: Resultados Homologados dos Itens (Seção 10.7 — rápido, exige só UG + datas)
        etapa_atual += 1
        barra.progress(etapa_atual / total_etapas, text=f"Buscando resultados homologados ({ini_str} a {fim_str})...")
        lote_res, _, err_res = consultar_paginas(
            sessao,
            "/modulo-contratacoes/3_consultarResultadoItensContratacoes_PNCP_14133",
            {
                "unidadeOrgaoCodigoUnidade": str(uasg),
                "dataResultadoPncpInicial": ini_str,
                "dataResultadoPncpFinal": fim_str,
            },
            tamanho_pagina=500,
            timeout_leitura=20,
        )
        lista_resultados.extend(lote_res)
        if err_res:
            avisos.append(f"Resultados 10.7 ({ini_str} a {fim_str}): {err_res}")

        # Passo B: Itens das Contratações (Seção 10.6 — com materialOuServico='M' e 'S')
        etapa_atual += 1
        barra.progress(etapa_atual / total_etapas, text=f"Buscando detalhamento de itens ({ini_str} a {fim_str})...")
        for tipo in ["M", "S"]:
            lote_it, _, err_it = consultar_paginas(
                sessao,
                "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133",
                {
                    "unidadeOrgaoCodigoUnidade": int(uasg),
                    "materialOuServico": tipo,
                    "dataInclusaoPncpInicial": ini_str,
                    "dataInclusaoPncpFinal": fim_str,
                },
                tamanho_pagina=250,
                timeout_leitura=18,
            )
            lista_itens.extend(lote_it)
            if err_it:
                avisos.append(f"Itens 10.6 [{tipo}] ({ini_str} a {fim_str}): {err_it}")

    barra.empty()

    # Trata DataFrame 10.6 (Itens)
    if lista_itens:
        df_i = pd.DataFrame(lista_itens)
        if "idCompraItem" in df_i.columns:
            df_i = df_i.drop_duplicates(subset=["idCompraItem"], keep="last")
        for col in COLUNAS_ITENS_10_6:
            if col not in df_i.columns:
                df_i[col] = None
        df_i = df_i[COLUNAS_ITENS_10_6].copy()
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
        df_i = pd.DataFrame(columns=COLUNAS_ITENS_10_6)

    # Trata DataFrame 10.7 (Resultados Homologados)
    if lista_resultados:
        df_r = pd.DataFrame(lista_resultados)
        if "idCompraItem" in df_r.columns:
            df_r = df_r.drop_duplicates(subset=["idCompraItem"], keep="last")
        for col in COLUNAS_RESULTADOS_10_7:
            if col not in df_r.columns:
                df_r[col] = None
        df_r = df_r[COLUNAS_RESULTADOS_10_7].copy()
        for col_num in [
            "quantidadeHomologada",
            "valorUnitarioHomologado",
            "valorTotalHomologado",
            "percentualDesconto",
        ]:
            df_r[col_num] = pd.to_numeric(df_r[col_num], errors="coerce")
    else:
        df_r = pd.DataFrame(columns=COLUNAS_RESULTADOS_10_7)

    return df_i, df_r, avisos


# ==============================================================================
# INTERFACE PRINCIPAL
# ==============================================================================
st.title(f"📊 SISOBTENÇÃO — HOSPITAL NAVAL DE BRASÍLIA (UG {UASG_PADRAO})")

with st.sidebar:
    st.header("⚙️ Configurações")
    anos = st.selectbox(
        "Período de consulta",
        [1, 2, 3],
        index=0,
        format_func=lambda x: f"Últimos {x} ano(s)",
    )

    if st.button("🔄 Atualizar contratações agora", width="stretch"):
        carregar_contratacoes.clear()
        carregar_itens_e_resultados.clear()
        st.session_state["itens_carregados"] = False
        st.rerun()

# Carga imediata e leve das Contratações
df, ultima_sync, avisos_cont = carregar_contratacoes(UASG_PADRAO, anos)

if ultima_sync:
    st.caption(f"Contratações sincronizadas em: **{ultima_sync}** (Cache ativo por 6h)")

if avisos_cont:
    with st.expander("⚠️ Avisos na consulta de contratações", expanded=False):
        for av in set(avisos_cont):
            st.warning(av)

if df.empty:
    st.warning("Nenhuma contratação encontrada para a UG e período selecionados.")
    st.stop()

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

aba_dispensas, aba_itens, aba_geral = st.tabs([
    f"⚡ Dispensas c/ Disputa ({len(df_disp)})",
    "📦 Itens e Vencedores",
    f"🏛️ Todas as Contratações ({len(df)})",
])

# ------------------------------------------------------------------------------
# ABA 1: DASHBOARD DE DISPENSAS COM DISPUTA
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
            width="stretch",
            hide_index=True,
        )

        csv_disp = df_disp_view[["Status_Disputa"] + COLUNAS_CONTRATACOES].to_csv(
            index=False, sep=";", encoding="utf-8-sig"
        ).encode("utf-8-sig")
        st.download_button(
            "📥 Baixar Dispensas com Disputa (CSV)",
            data=csv_disp,
            file_name=f"dispensas_disputa_ug_{UASG_PADRAO}.csv",
            mime="text/csv",
        )

# ------------------------------------------------------------------------------
# ------------------------------------------------------------------------------
# ABA 2: ITENS E EMPRESAS VENCEDORAS (FILTRO PRÉVIO + BUSCA POR IDCOMPRA)
# ------------------------------------------------------------------------------
with aba_itens:
    st.subheader("Itens Licitados, Valores Homologados e Empresas Vencedoras")
    st.caption(
        "Selecione o ano, a modalidade e (opcionalmente) um processo específico para buscar os itens diretamente pelo ID da contratação."
    )

    col_s1, col_s2, col_s3 = st.columns([1, 1.5, 2.5])

    # 1. Filtro de Ano (a partir da base já carregada)
    anos_disponiveis = sorted(df["anoCompraPncp"].dropna().astype(int).unique().tolist(), reverse=True)
    ano_sel = col_s1.selectbox("Ano da Compra:", ["Todos"] + anos_disponiveis, key="itens_ano_sel")

    df_pre = df.copy()
    if ano_sel != "Todos":
        df_pre = df_pre[df_pre["anoCompraPncp"] == ano_sel]

    # 2. Filtro de Modalidade / Tipo (Dispensa, Pregão, Inexigibilidade...)
    modalidades_disp = sorted(df_pre["modalidadeNome"].dropna().unique().tolist())
    mod_sel = col_s2.selectbox("Modalidade / Tipo:", ["Todas"] + modalidades_disp, key="itens_mod_sel")

    if mod_sel != "Todas":
        df_pre = df_pre[df_pre["modalidadeNome"] == mod_sel]

    # 3. Filtro de Processo Específico (ou todos do recorte)
    mapa_opcoes_proc = {"📋 Todos os processos deste filtro": None}
    for _, r in df_pre.iterrows():
        proc_txt = r["processo"] if pd.notna(r["processo"]) and str(r["processo"]).strip() else r["numeroControlePNCP"]
        obj_curto = str(r["objetoCompra"] or "")[:55]
        rotulo = f"{proc_txt} | {r['modalidadeNome']} — {obj_curto}..."
        mapa_opcoes_proc[rotulo] = str(r["idCompra"])

    proc_escolhido_lbl = col_s3.selectbox(
        "Processo específico (mais rápido):",
        list(mapa_opcoes_proc.keys()),
        key="itens_proc_sel",
    )
    id_proc_unico = mapa_opcoes_proc[proc_escolhido_lbl]

    if id_proc_unico:
        ids_alvo = [id_proc_unico]
    else:
        ids_alvo = df_pre["idCompra"].dropna().astype(str).unique().tolist()

    st.info(f"Recorte atual: **{len(ids_alvo)}** contratação(ões) selecionada(s) para consulta.")

    if st.button("🔍 Carregar Itens e Vencedores da Seleção", type="primary", disabled=(len(ids_alvo) == 0)):
        st.session_state["ids_busca_itens"] = tuple(ids_alvo)

    ids_salvos = st.session_state.get("ids_busca_itens")
    if ids_salvos:
        df_itens, df_res, avisos_it = carregar_itens_por_compras(UASG_PADRAO, ids_salvos)

        if avisos_it:
            with st.expander("⚠️ Avisos da API de Itens/Resultados", expanded=False):
                for av in set(avisos_it):
                    st.warning(av)

        mapa_proc = df[["idCompra", "processo", "modalidadeNome", "numeroControlePNCP", "objetoCompra"]].drop_duplicates("idCompra")
        mapa_proc["idCompra"] = mapa_proc["idCompra"].astype(str)

        if not df_itens.empty:
            df_itens["idCompra"] = df_itens["idCompra"].astype(str)
            df_itens_enriq = df_itens.merge(mapa_proc, on="idCompra", how="left")

            if not df_res.empty and "idCompraItem" in df_itens_enriq.columns and df_itens_enriq["idCompraItem"].notna().any():
                cols_extra_res = [
                    "idCompraItem",
                    "porteFornecedorNome",
                    "percentualDesconto",
                    "valorUnitarioHomologado",
                    "valorTotalHomologado",
                    "nomeRazaoSocialFornecedor",
                    "niFornecedor",
                ]
                df_itens_enriq = df_itens_enriq.merge(df_res[cols_extra_res], on="idCompraItem", how="left")
                df_itens_enriq["Empresa_Vencedora"] = df_itens_enriq["nomeRazaoSocialFornecedor"].fillna(
                    df_itens_enriq["nomeFornecedor"]
                )
                df_itens_enriq["CNPJ_CPF_Vencedor"] = df_itens_enriq["niFornecedor"].fillna(
                    df_itens_enriq["codFornecedor"]
                )
                df_itens_enriq["Valor_Homologado_Final"] = df_itens_enriq["valorTotalHomologado"].fillna(
                    df_itens_enriq["valorTotalResultado"]
                )
            else:
                df_itens_enriq["Empresa_Vencedora"] = df_itens_enriq["nomeFornecedor"]
                df_itens_enriq["CNPJ_CPF_Vencedor"] = df_itens_enriq["codFornecedor"]
                df_itens_enriq["Valor_Homologado_Final"] = df_itens_enriq["valorTotalResultado"]

            tot_hom = df_itens_enriq["Valor_Homologado_Final"].sum(min_count=1)
            tot_hom = 0.0 if pd.isna(tot_hom) else tot_hom
            itens_hom = df_itens_enriq[df_itens_enriq["Valor_Homologado_Final"].notna()]
            economia = (itens_hom["valorTotal"].fillna(0) - itens_hom["Valor_Homologado_Final"].fillna(0)).sum()

            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Total de Itens", len(df_itens_enriq))
            m2.metric("Itens Homologados", len(itens_hom))
            m3.metric("Total Homologado", f"R$ {tot_hom:,.2f}")
            m4.metric("Economia vs. Estimado", f"R$ {economia:,.2f}")

            st.divider()

            c1, c2 = st.columns(2)
            filtro_forn = c1.text_input("Filtrar por Empresa Vencedora ou CNPJ:", key="filtro_forn_itens")
            filtro_item = c2.text_input("Filtrar por Descrição do Item, Processo ou CATMAT/CATSER:", key="filtro_desc_itens")

            df_view = df_itens_enriq.copy()
            if filtro_forn:
                mask_f = (
                    df_view["Empresa_Vencedora"].fillna("").str.contains(filtro_forn, case=False)
                    | df_view["CNPJ_CPF_Vencedor"].fillna("").str.contains(filtro_forn, case=False)
                )
                df_view = df_view[mask_f]
            if filtro_item:
                mask_i = (
                    df_view["descricaoResumida"].fillna("").str.contains(filtro_item, case=False)
                    | df_view["processo"].fillna("").str.contains(filtro_item, case=False)
                    | df_view["codItemCatalogo"].astype(str).str.contains(filtro_item, case=False)
                )
                df_view = df_view[mask_i]

            cols_exibir = [
                c for c in [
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
                    "CNPJ_CPF_Vencedor",
                    "Empresa_Vencedora",
                    "porteFornecedorNome",
                    "valorUnitarioResultado",
                    "Valor_Homologado_Final",
                    "percentualDesconto",
                    "dataResultado",
                    "numeroControlePNCP",
                ] if c in df_view.columns
            ]
            st.dataframe(df_view[cols_exibir], width="stretch", hide_index=True)

            csv_it = df_view[cols_exibir].to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
            st.download_button(
                "📥 Baixar Itens e Vencedores (CSV)",
                data=csv_it,
                file_name=f"itens_vencedores_ug_{UASG_PADRAO}.csv",
                mime="text/csv",
            )

        elif not df_res.empty:
            df_res["idCompra"] = df_res["idCompra"].astype(str)
            df_res_enriq = df_res.merge(mapa_proc, on="idCompra", how="left")
            st.dataframe(df_res_enriq, width="stretch", hide_index=True)

            csv_res = df_res_enriq.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
            st.download_button(
                "📥 Baixar Resultados Homologados (CSV)",
                data=csv_res,
                file_name=f"resultados_homologados_ug_{UASG_PADRAO}.csv",
                mime="text/csv",
            )
        else:
            st.warning("Nenhum item ou resultado homologado encontrado para as contratações selecionadas.")

# ------------------------------------------------------------------------------
# ABA 3: TODAS AS CONTRATAÇÕES (APENAS AS 20 COLUNAS)
# ------------------------------------------------------------------------------
with aba_geral:
    st.subheader("Base Consolidada de Contratações (20 Colunas)")
    st.dataframe(df[COLUNAS_CONTRATACOES], width="stretch", hide_index=True)

    csv_geral = df[COLUNAS_CONTRATACOES].to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        "📥 Baixar Base de Contratações (CSV)",
        data=csv_geral,
        file_name=f"contratacoes_ug_{UASG_PADRAO}.csv",
        mime="text/csv",
    )