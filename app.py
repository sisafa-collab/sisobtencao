from datetime import date, timedelta
import time
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import streamlit as st

try:
    import plotly.express as px
    TEM_PLOTLY = True
except ImportError:
    TEM_PLOTLY = False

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
        read=0,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
    )
    adaptador = HTTPAdapter(max_retries=estrategia)
    sessao.mount("https://", adaptador)
    sessao.mount("http://", adaptador)
    return sessao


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
# ETAPA 1: CARGA DAS CONTRATAÇÕES (SEÇÃO 10.5)
# ==============================================================================
@st.cache_data(ttl=21600, show_spinner="Carregando contratações da UG 787700...")
def carregar_contratacoes(uasg: str, anos_historico: int = 1):
    hoje = date.today()
    data_ini = date(hoje.year - anos_historico + 1, 1, 1)
    dt_ini_str = data_ini.strftime("%Y-%m-%d")
    dt_fim_str = hoje.strftime("%Y-%m-%d")

    sessao = criar_sessao_http(max_retries=1)
    lista_pncp = []
    avisos = []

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
            timeout_leitura=25,
        )
        lista_pncp.extend(itens)
        if err:
            avisos.append(f"{nome_mod}: {err}")

    cols_internas = ["idCompra"] + COLUNAS_CONTRATACOES
    if lista_pncp:
        df_c = pd.DataFrame(lista_pncp).drop_duplicates(subset=["idCompra"], keep="last")
        for col in cols_internas:
            if col not in df_c.columns:
                df_c[col] = None
        df_c = df_c[cols_internas].copy()
        df_c["idCompra"] = df_c["idCompra"].fillna("").astype(str).str.strip()
        df_c["anoCompraPncp"] = pd.to_numeric(df_c["anoCompraPncp"], errors="coerce").astype("Int64")
        df_c["valorTotalEstimado_num"] = pd.to_numeric(df_c["valorTotalEstimado"], errors="coerce")
        df_c["valorTotalHomologado_num"] = pd.to_numeric(df_c["valorTotalHomologado"], errors="coerce")
    else:
        df_c = pd.DataFrame(columns=cols_internas)

    ultima_sync = pd.Timestamp.now(tz="America/Sao_Paulo").strftime("%d/%m/%Y %H:%M")
    return df_c, ultima_sync, avisos


# ==============================================================================
# ETAPA 2: CONSULTA CACHEADA POR IDCOMPRA (SEÇÕES 10.6 E 10.7)
# ==============================================================================
@st.cache_data(ttl=21600, show_spinner=False)
def consultar_detalhe_compra(uasg: str, id_comp: str):
    sessao = criar_sessao_http(max_retries=1)
    avisos = []

    lote_it, status_it, err_it = consultar_paginas(
        sessao,
        "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133",
        {"idCompra": str(id_comp)},
        tamanho_pagina=500,
        timeout_leitura=20,
    )
    if status_it == 400 and not lote_it:
        lote_it, _, err_it = consultar_paginas(
            sessao,
            "/modulo-contratacoes/2_consultarItensContratacoes_PNCP_14133",
            {"idCompra": str(id_comp), "unidadeOrgaoCodigoUnidade": str(uasg)},
            tamanho_pagina=500,
            timeout_leitura=20,
        )
    if err_it:
        avisos.append(f"Itens [{id_comp}]: {err_it}")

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
    if err_res:
        avisos.append(f"Resultados [{id_comp}]: {err_res}")

    return lote_it, lote_res, avisos


def carregar_itens_por_compras(uasg: str, ids_compra: tuple[str, ...]):
    lista_itens = []
    lista_resultados = []
    avisos = []

    total = len(ids_compra)
    barra = st.progress(0, text=f"Consultando 0 de {total} contratação(ões)...")

    for idx, id_comp in enumerate(ids_compra, start=1):
        barra.progress(idx / total, text=f"Buscando itens e vencedor ({idx}/{total}) — Compra {id_comp}...")
        lote_it, lote_res, av_comp = consultar_detalhe_compra(uasg, id_comp)
        lista_itens.extend(lote_it)
        lista_resultados.extend(lote_res)
        avisos.extend(av_comp)

    barra.empty()

    if lista_itens:
        df_i = pd.DataFrame(lista_itens)
        for col in COLUNAS_ITENS_10_6:
            if col not in df_i.columns:
                df_i[col] = None
        df_i = df_i[COLUNAS_ITENS_10_6].copy()
        df_i["idCompra"] = df_i["idCompra"].fillna("").astype(str).str.strip()
        df_i["idCompraItem"] = df_i["idCompraItem"].fillna("").astype(str).str.strip()
        if (df_i["idCompraItem"] != "").any():
            df_i = df_i.drop_duplicates(subset=["idCompraItem"], keep="last")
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

    if lista_resultados:
        df_r = pd.DataFrame(lista_resultados)
        for col in COLUNAS_RESULTADOS_10_7:
            if col not in df_r.columns:
                df_r[col] = None
        df_r = df_r[COLUNAS_RESULTADOS_10_7].copy()
        df_r["idCompra"] = df_r["idCompra"].fillna("").astype(str).str.strip()
        df_r["idCompraItem"] = df_r["idCompraItem"].fillna("").astype(str).str.strip()
        if (df_r["idCompraItem"] != "").any():
            df_r = df_r.drop_duplicates(subset=["idCompraItem"], keep="last")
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
# ETAPA 3: BUSCADOR DE ADESÕES — ARPs (MÓDULOS CATMAT/CATSER, ARP E UASG)
# ==============================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def buscar_catalogo_item(tipo_item: str, termo: str) -> pd.DataFrame:
    sessao = criar_sessao_http(max_retries=1)
    termo_limpo = termo.strip().upper()

    if tipo_item == "Material":
        itens, _, _ = consultar_paginas(
            sessao,
            "/modulo-material/4_consultarItemMaterial",
            {"descricaoItem": termo_limpo, "statusItem": True},
            tamanho_pagina=100,
            timeout_leitura=20,
        )
        if not itens:
            return pd.DataFrame()
        df_cat = pd.DataFrame(itens)
        if "codigoItem" in df_cat.columns and "descricaoItem" in df_cat.columns:
            return df_cat[["codigoItem", "descricaoItem"]].dropna().drop_duplicates("codigoItem")
        return pd.DataFrame()

    # Serviço (CATSER)
    itens, status, _ = consultar_paginas(
        sessao,
        "/modulo-servico/6_consultarItemServico",
        {"descricaoServico": termo_limpo, "statusServico": True},
        tamanho_pagina=100,
        timeout_leitura=20,
    )
    if status == 400 and not itens:
        itens, _, _ = consultar_paginas(
            sessao,
            "/modulo-servico/6_consultarItemServico",
            {"descricaoItem": termo_limpo},
            tamanho_pagina=100,
            timeout_leitura=20,
        )
    if not itens:
        return pd.DataFrame()

    df_cat = pd.DataFrame(itens)
    col_cod = "codigoServico" if "codigoServico" in df_cat.columns else "codigoItem"
    col_desc = "descricaoServico" if "descricaoServico" in df_cat.columns else "descricaoItem"
    if col_cod in df_cat.columns and col_desc in df_cat.columns:
        df_cat = df_cat[[col_cod, col_desc]].dropna().drop_duplicates(col_cod)
        df_cat.columns = ["codigoItem", "descricaoItem"]
        return df_cat
    return pd.DataFrame()


@st.cache_data(ttl=86400, show_spinner=False)
def obter_info_uasg_e_esfera(codigo_uasg: int) -> dict:
    info = {"siglaUf": "N/D", "municipio": "", "nomeUasg": str(codigo_uasg), "esfera": ""}
    sessao = criar_sessao_http(max_retries=1)
    try:
        r_uasg = sessao.get(
            f"{BASE_URL}/modulo-uasg/1_consultarUasg",
            params={"codigoUasg": str(codigo_uasg), "statusUasg": True},
            timeout=(6, 12),
        )
        if r_uasg.status_code == 200:
            res_u = r_uasg.json().get("resultado", [])
            if res_u:
                u = res_u[0]
                info["siglaUf"] = u.get("siglaUf", "N/D") or "N/D"
                info["municipio"] = u.get("nomeMunicipioIbge", "")
                info["nomeUasg"] = u.get("nomeUasg", str(codigo_uasg))
                cod_orgao = u.get("codigoOrgao")
                if cod_orgao:
                    r_org = sessao.get(
                        f"{BASE_URL}/modulo-uasg/2_consultarOrgao",
                        params={"codigoOrgao": cod_orgao, "statusOrgao": True},
                        timeout=(6, 12),
                    )
                    if r_org.status_code == 200:
                        res_o = r_org.json().get("resultado", [])
                        if res_o:
                            info["esfera"] = str(res_o[0].get("esfera", "")).strip().upper()
    except Exception:
        pass
    return info


@st.cache_data(ttl=1800, show_spinner=False)
def buscar_atas_para_adesao(codigo_item: int, tipo_item: str, apenas_federal: bool = True) -> pd.DataFrame:
    hoje = date.today()
    data_min = (hoje - timedelta(days=730)).strftime("%Y-%m-%d")
    data_max = hoje.strftime("%Y-%m-%d")

    sessao = criar_sessao_http(max_retries=1)
    itens, _, _ = consultar_paginas(
        sessao,
        "/modulo-arp/2_consultarARPItem",
        {
            "codigoItem": int(codigo_item),
            "dataVigenciaInicialMin": data_min,
            "dataVigenciaInicialMax": data_max,
        },
        tamanho_pagina=500,
        timeout_leitura=30,
    )

    if not itens:
        return pd.DataFrame()

    df = pd.DataFrame(itens)
    if "tipoItem" in df.columns:
        sigla_tipo = "M" if tipo_item == "Material" else "S"
        df = df[df["tipoItem"].fillna("").astype(str).str.upper().str.startswith(sigla_tipo)]

    df["dataVigenciaFinal_dt"] = pd.to_datetime(df.get("dataVigenciaFinal"), errors="coerce").dt.date
    df["maximoAdesao_num"] = pd.to_numeric(df.get("maximoAdesao"), errors="coerce").fillna(0)
    df["itemExcluido_bool"] = df.get("itemExcluido", False).fillna(False).astype(bool)

    df = df[
        (~df["itemExcluido_bool"])
        & (df["maximoAdesao_num"] > 0)
        & (df["dataVigenciaFinal_dt"] >= hoje)
    ].copy()

    if df.empty:
        return pd.DataFrame()

    registros_finais = []
    total = len(df)
    barra = st.progress(0, text=f"Verificando saldos de adesão em {total} ata(s) vigente(s)...")

    for idx, (_, row) in enumerate(df.iterrows(), start=1):
        barra.progress(idx / total, text=f"Checando saldo de carona ({idx}/{total})...")
        uasg = int(row["codigoUnidadeGerenciadora"])
        num_ata = str(row["numeroAtaRegistroPreco"])
        num_item = str(row["numeroItem"])

        meta_uasg = obter_info_uasg_e_esfera(uasg)
        if apenas_federal and meta_uasg["esfera"] != "F":
            continue

        # Checa saldo real disponível para carona (Endpoint 11.3)
        saldo_adesao = float(row["maximoAdesao_num"])
        try:
            r_saldo = sessao.get(
                f"{BASE_URL}/modulo-arp/3_consultarUnidadesItem",
                params={"numeroAta": num_ata, "unidadeGerenciadora": str(uasg), "numeroItem": num_item},
                timeout=(6, 12),
            )
            if r_saldo.status_code == 200:
                res_s = r_saldo.json().get("resultado", [])
                if res_s and res_s[0].get("saldoAdesao") is not None:
                    saldo_adesao = float(res_s[0]["saldoAdesao"])
        except Exception:
            pass

        if saldo_adesao <= 0:
            continue

        # Busca link oficial da Ata no PNCP (Endpoint 11.1)
        link_pncp = ""
        try:
            r_ata = sessao.get(
                f"{BASE_URL}/modulo-arp/1_consultarARP",
                params={
                    "numeroAtaRegistroPreco": num_ata,
                    "codigoUnidadeGerenciadora": uasg,
                    "dataVigenciaInicialMin": data_min,
                    "dataVigenciaInicialMax": data_max,
                },
                timeout=(6, 12),
            )
            if r_ata.status_code == 200:
                res_a = r_ata.json().get("resultado", [])
                if res_a:
                    link_pncp = res_a[0].get("linkAtaPNCP") or res_a[0].get("linkCompraPNCP", "")
        except Exception:
            pass

        registros_finais.append({
            "UF": meta_uasg["siglaUf"],
            "UASG": str(uasg),
            "Órgão / Unidade Gerenciadora": meta_uasg["nomeUasg"],
            "Nº Ata": num_ata,
            "Item": num_item,
            "Descrição": row.get("descricaoItem", ""),
            "Valor Unit. (R$)": pd.to_numeric(row.get("valorUnitario"), errors="coerce"),
            "Saldo Carona": saldo_adesao,
            "Vigência Até": row["dataVigenciaFinal_dt"].strftime("%d/%m/%Y"),
            "Fornecedor": row.get("nomeRazaoSocialFornecedor", ""),
            "Baixar Ata (PNCP)": link_pncp,
        })

    barra.empty()
    return pd.DataFrame(registros_finais)


@st.cache_data(ttl=86400, show_spinner=False)
def carregar_geojson_brasil():
    url_geo = "https://raw.githubusercontent.com/codeforamerica/click_that_hood/master/public/data/brazil-states.geojson"
    return requests.get(url_geo, timeout=15).json()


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
        consultar_detalhe_compra.clear()
        buscar_catalogo_item.clear()
        buscar_atas_para_adesao.clear()
        st.session_state.pop("ids_busca_itens", None)
        st.session_state.pop("df_adesoes_resultado", None)
        st.rerun()

# Carga das Contratações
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

aba_dispensas, aba_itens, aba_geral, aba_adesao = st.tabs([
    f"⚡ Dispensas c/ Disputa ({len(df_disp)})",
    "📦 Itens e Vencedores",
    f"🏛️ Todas as Contratações ({len(df)})",
    "🤝 Adesão (ARPs)",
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
# ABA 2: ITENS E EMPRESAS VENCEDORAS (FILTRO PRÉVIO + BUSCA POR IDCOMPRA)
# ------------------------------------------------------------------------------
with aba_itens:
    st.subheader("Itens Licitados, Valores Homologados e Empresas Vencedoras")
    st.caption(
        "Selecione o ano, a modalidade e (opcionalmente) um processo específico para buscar os itens diretamente pelo ID da contratação."
    )

    col_s1, col_s2, col_s3 = st.columns([1, 1.5, 2.5])

    anos_disponiveis = sorted(df["anoCompraPncp"].dropna().astype(int).unique().tolist(), reverse=True)
    ano_sel = col_s1.selectbox("Ano da Compra:", ["Todos"] + anos_disponiveis, key="itens_ano_sel")

    df_pre = df.copy()
    if ano_sel != "Todos":
        df_pre = df_pre[df_pre["anoCompraPncp"] == ano_sel]

    modalidades_disp = sorted(df_pre["modalidadeNome"].dropna().unique().tolist())
    mod_sel = col_s2.selectbox("Modalidade / Tipo:", ["Todas"] + modalidades_disp, key="itens_mod_sel")

    if mod_sel != "Todas":
        df_pre = df_pre[df_pre["modalidadeNome"] == mod_sel]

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
        ids_alvo = [i for i in df_pre["idCompra"].dropna().astype(str).unique().tolist() if i]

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

        if not df_itens.empty:
            df_itens_enriq = df_itens.merge(mapa_proc, on="idCompra", how="left")

            if not df_res.empty and (df_itens_enriq["idCompraItem"] != "").any():
                cols_extra_res = [
                    "idCompraItem",
                    "porteFornecedorNome",
                    "percentualDesconto",
                    "valorUnitarioHomologado",
                    "valorTotalHomologado",
                    "nomeRazaoSocialFornecedor",
                    "niFornecedor",
                ]
                df_res_valido = df_res[df_res["idCompraItem"] != ""][cols_extra_res].drop_duplicates("idCompraItem")
                df_itens_enriq = df_itens_enriq.merge(df_res_valido, on="idCompraItem", how="left")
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

# ------------------------------------------------------------------------------
# ABA 4: BUSCADOR DE ADESÕES (ATAS DE REGISTRO DE PREÇOS - CARONA)
# ------------------------------------------------------------------------------
with aba_adesao:
    st.subheader("🤝 Buscador de Atas de Registro de Preços para Adesão (Carona)")
    st.caption(
        "Pesquise materiais (CATMAT) ou serviços (CATSER) em atas vigentes com saldo real disponível para adesão no PNCP."
    )

    col_a1, col_a2 = st.columns([1, 3])
    tipo_item_arp = col_a1.selectbox("Tipo de item:", ["Material", "Serviço"], key="arp_tipo_item")
    termo_arp = col_a2.text_input(
        "Nome ou palavra-chave do item (mín. 3 letras):",
        placeholder="Ex: DERMATOSCOPIO, SERINGA, LUVA, MANUTENCAO...",
        key="arp_termo_busca",
    )

    item_arp_escolhido = None
    if termo_arp and len(termo_arp.strip()) >= 3:
        with st.spinner("Consultando catálogo oficial CATMAT/CATSER..."):
            df_cat_arp = buscar_catalogo_item(tipo_item_arp, termo_arp)

        if not df_cat_arp.empty:
            df_cat_arp["rotulo"] = (
                df_cat_arp["codigoItem"].astype(str)
                + " — "
                + df_cat_arp["descricaoItem"].astype(str).str.slice(0, 120)
            )
            sel_cat = st.selectbox(
                f"Selecione o código {'CATMAT' if tipo_item_arp == 'Material' else 'CATSER'} exato ({len(df_cat_arp)} encontrado(s)):",
                df_cat_arp["rotulo"].tolist(),
                key="arp_sel_catalogo",
            )
            item_arp_escolhido = int(sel_cat.split(" — ")[0])
        else:
            st.warning("Nenhum item ativo encontrado no catálogo com essa descrição.")

    apenas_federal = st.checkbox(
        "Buscar somente atas da esfera federal",
        value=True,
        key="arp_apenas_federal",
    )

    if st.button(
        "🚀 Buscar Atas Vigentes para Adesão",
        type="primary",
        disabled=(item_arp_escolhido is None),
        width="stretch",
        key="btn_buscar_arp",
    ):
        st.session_state["df_adesoes_resultado"] = buscar_atas_para_adesao(
            item_arp_escolhido, tipo_item_arp, apenas_federal
        )

    df_arp_res = st.session_state.get("df_adesoes_resultado")
    if df_arp_res is not None:
        if df_arp_res.empty:
            st.info("Nenhuma ata vigente com saldo disponível para adesão foi encontrada para este item.")
        else:
            st.success(f"Encontrada(s) **{len(df_arp_res)}** ata(s) vigente(s) com saldo disponível para adesão.")

            menor_preco = df_arp_res["Valor Unit. (R$)"].min()
            saldo_total = df_arp_res["Saldo Carona"].sum()

            a1, a2, a3, a4 = st.columns(4)
            a1.metric("Atas Disponíveis", len(df_arp_res))
            a2.metric("Estados (UFs)", df_arp_res["UF"].nunique())
            a3.metric("Menor Valor Unitário", f"R$ {0.0 if pd.isna(menor_preco) else menor_preco:,.2f}")
            a4.metric("Saldo Total p/ Carona", f"{saldo_total:,.0f}")

            st.divider()

            df_uf = df_arp_res.groupby("UF", as_index=False).agg(
                Atas=("Nº Ata", "count"),
                Saldo_Total=("Saldo Carona", "sum"),
            )

            if TEM_PLOTLY:
                try:
                    geojson_br = carregar_geojson_brasil()
                    fig_arp = px.choropleth(
                        df_uf,
                        geojson=geojson_br,
                        locations="UF",
                        featureidkey="properties.sigla",
                        color="Atas",
                        color_continuous_scale="Tealgrn",
                        hover_data={"UF": True, "Atas": True, "Saldo_Total": True},
                        title="Distribuição das Atas por Estado (UF)",
                    )
                    fig_arp.update_geos(fitbounds="locations", visible=False)
                    fig_arp.update_layout(
                        margin={"r": 0, "t": 40, "l": 0, "b": 0},
                        paper_bgcolor="rgba(0,0,0,0)",
                        geo_bgcolor="rgba(0,0,0,0)",
                    )
                    st.plotly_chart(fig_arp, width="stretch")
                except Exception:
                    st.bar_chart(df_uf.set_index("UF")["Atas"])
            else:
                st.bar_chart(df_uf.set_index("UF")["Atas"])

            ufs_disp = ["Todos"] + sorted(df_arp_res["UF"].dropna().unique().tolist())
            uf_sel = st.selectbox("Filtrar resultados por Estado (UF):", ufs_disp, key="arp_filtro_uf")
            df_arp_view = df_arp_res if uf_sel == "Todos" else df_arp_res[df_arp_res["UF"] == uf_sel]

            st.dataframe(
                df_arp_view,
                width="stretch",
                hide_index=True,
                column_config={
                    "Valor Unit. (R$)": st.column_config.NumberColumn(format="R$ %.2f"),
                    "Baixar Ata (PNCP)": st.column_config.LinkColumn(
                        "Ata no PNCP",
                        display_text="📥 Abrir / Baixar Ata",
                    ),
                },
            )

            csv_arp = df_arp_view.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
            st.download_button(
                "📥 Baixar Atas para Adesão (CSV)",
                data=csv_arp,
                file_name=f"adesoes_arp_ug_{UASG_PADRAO}.csv",
                mime="text/csv",
            )