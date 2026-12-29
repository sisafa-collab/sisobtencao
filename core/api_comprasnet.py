from datetime import date, timedelta
import time
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import streamlit as st

BASE_URL = "https://dadosabertos.compras.gov.br"
PNCP_SEARCH_URL = "https://pncp.gov.br/api/search/"
UASG_PADRAO = "787700"

MODALIDADES_PNCP = {
    5: "Pregão",
    6: "Dispensa de Licitação",
    7: "Inexigibilidade",
    3: "Concorrência",
    12: "Credenciamento",
}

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
# ETAPA 3: CATÁLOGO CATMAT/CATSER, ARPs, UASG E PNCP
# ==============================================================================
@st.cache_data(ttl=86400, show_spinner=False)
def carregar_geojson_brasil() -> dict:
    url = "https://raw.githubusercontent.com/codeforamerica/click_that_hood/master/public/data/brazil-states.geojson"
    resp = requests.get(url, timeout=15)
    resp.raise_for_status()
    return resp.json()


@st.cache_data(ttl=86400, show_spinner=False)
def consultar_info_uasg(codigo_uasg: str) -> dict:
    uasg_str = str(codigo_uasg).strip().zfill(6)
    sessao = criar_sessao_http()
    try:
        resp = sessao.get(
            f"{BASE_URL}/modulo-uasg/1_consultarUasg",
            params={"codigoUasg": uasg_str, "pagina": 1, "tamanhoPagina": 10},
            timeout=(8, 20),
        )
        if resp.status_code == 200:
            res = resp.json().get("resultado", [])
            if res:
                item = res[0]
                return {
                    "siglaUf": item.get("siglaUf") or "N/I",
                    "nomeUasg": item.get("nomeUasg") or f"UASG {uasg_str}",
                    "codigoOrgao": item.get("codigoOrgao"),
                }
    except requests.exceptions.RequestException:
        pass
    return {"siglaUf": "N/I", "nomeUasg": f"UASG {uasg_str}", "codigoOrgao": None}


@st.cache_data(ttl=86400, show_spinner=False)
def consultar_esfera_orgao(codigo_orgao) -> str:
    if not codigo_orgao:
        return "N/I"
    sessao = criar_sessao_http()
    try:
        resp = sessao.get(
            f"{BASE_URL}/modulo-uasg/2_consultarOrgao",
            params={"codigoOrgao": int(codigo_orgao), "pagina": 1, "tamanhoPagina": 10},
            timeout=(8, 20),
        )
        if resp.status_code == 200:
            res = resp.json().get("resultado", [])
            if res:
                return str(res[0].get("esfera") or "N/I").strip().upper()
    except (requests.exceptions.RequestException, ValueError):
        pass
    return "N/I"


@st.cache_data(ttl=3600, show_spinner=False)
def consultar_link_ata_pncp(numero_ata: str, uasg_gerenciadora: str) -> str:
    uasg_str = str(uasg_gerenciadora).strip().zfill(6)
    sessao = criar_sessao_http()
    try:
        resp = sessao.get(
            f"{BASE_URL}/modulo-arp/1_consultarARP",
            params={
                "numeroAtaRegistroPreco": str(numero_ata).strip(),
                "codigoUnidadeGerenciadora": uasg_str,
                "pagina": 1,
                "tamanhoPagina": 10,
            },
            timeout=(8, 20),
        )
        if resp.status_code == 200:
            res = resp.json().get("resultado", [])
            if res:
                ata = res[0]
                link = ata.get("linkAtaPNCP") or ata.get("linkCompraPNCP")
                if link:
                    return str(link)
                ctrl = str(ata.get("numeroControlePncpAta") or "").strip()
                if "-" in ctrl and "/" in ctrl:
                    partes, ano = ctrl.split("/", 1)
                    segs = partes.split("-")
                    if len(segs) >= 3:
                        cnpj = segs[0]
                        seq = segs[-1].lstrip("0") or "0"
                        return f"https://pncp.gov.br/app/atas/{cnpj}/{ano}/{seq}"
    except requests.exceptions.RequestException:
        pass
    return f"https://pncp.gov.br/app/atas?q={requests.utils.quote(str(numero_ata))}"


@st.cache_data(ttl=1800, show_spinner=False)
def consultar_saldo_carona(
    numero_ata: str, uasg_gerenciadora: str, numero_item: int, maximo_adesao: float
) -> float:
    uasg_str = str(uasg_gerenciadora).strip().zfill(6)
    sessao = criar_sessao_http()
    try:
        resp = sessao.get(
            f"{BASE_URL}/modulo-arp/3_consultarUnidadesItem",
            params={
                "numeroAta": str(numero_ata).strip(),
                "unidadeGerenciadora": uasg_str,
                "numeroItem": int(numero_item),
                "pagina": 1,
                "tamanhoPagina": 50,
            },
            timeout=(8, 20),
        )
        if resp.status_code == 200:
            res = resp.json().get("resultado", [])
            if res:
                saldos = [
                    float(r["saldoAdesao"])
                    for r in res
                    if r.get("saldoAdesao") is not None
                ]
                if saldos:
                    return max(0.0, min(saldos))
    except (requests.exceptions.RequestException, ValueError, TypeError):
        pass
    return float(maximo_adesao or 0.0)


@st.cache_data(ttl=3600, show_spinner=False)
def buscar_catalogo_item(tipo_item: str, termo: str) -> pd.DataFrame:
    termo_limpo = str(termo).strip().upper()
    eh_codigo = termo_limpo.isdigit()
    if not eh_codigo and len(termo_limpo) < 3:
        return pd.DataFrame(columns=["codigoItem", "descricaoItem"])

    sessao = criar_sessao_http()
    registros = []

    try:
        if tipo_item == "Material":
            params_mat = {"pagina": 1, "tamanhoPagina": 100, "statusItem": True}
            if eh_codigo:
                params_mat["codigoItem"] = int(termo_limpo)
            else:
                params_mat["descricaoItem"] = termo_limpo

            resp = sessao.get(
                f"{BASE_URL}/modulo-material/4_consultarItemMaterial",
                params=params_mat,
                headers={"accept": "*/*"},
                timeout=(6, 12),
            )
            if resp.status_code == 200:
                registros = resp.json().get("resultado", []) or []

            if not registros and not eh_codigo:
                resp_pdm = sessao.get(
                    f"{BASE_URL}/modulo-material/3_consultarPdmMaterial",
                    params={"pagina": 1, "tamanhoPagina": 10, "nomePdm": termo_limpo, "statusPdm": True},
                    headers={"accept": "*/*"},
                    timeout=(6, 12),
                )
                if resp_pdm.status_code == 200:
                    pdms = resp_pdm.json().get("resultado", []) or []
                    for pdm in pdms[:3]:
                        cod_pdm = pdm.get("codigoPdm")
                        if cod_pdm:
                            r_it = sessao.get(
                                f"{BASE_URL}/modulo-material/4_consultarItemMaterial",
                                params={"pagina": 1, "tamanhoPagina": 50, "codigoPdm": int(cod_pdm), "statusItem": True},
                                headers={"accept": "*/*"},
                                timeout=(6, 12),
                            )
                            if r_it.status_code == 200:
                                registros.extend(r_it.json().get("resultado", []) or [])
        else:
            params_serv = {"pagina": 1, "tamanhoPagina": 100, "statusServico": True}
            if eh_codigo:
                params_serv["codigoServico"] = int(termo_limpo)
            else:
                params_serv["descricaoServico"] = termo_limpo

            resp = sessao.get(
                f"{BASE_URL}/modulo-servico/6_consultarItemServico",
                params=params_serv,
                headers={"accept": "*/*"},
                timeout=(6, 12),
            )
            if resp.status_code == 400:
                params_serv.pop("statusServico", None)
                resp = sessao.get(
                    f"{BASE_URL}/modulo-servico/6_consultarItemServico",
                    params=params_serv,
                    headers={"accept": "*/*"},
                    timeout=(6, 12),
                )
            if resp.status_code == 200:
                registros = resp.json().get("resultado", []) or []
    except requests.exceptions.RequestException:
        return pd.DataFrame(columns=["codigoItem", "descricaoItem"])

    if not registros:
        return pd.DataFrame(columns=["codigoItem", "descricaoItem"])

    df_cat = pd.DataFrame(registros)
    col_cod = next((c for c in ("codigoItem", "codigoServico") if c in df_cat.columns), None)
    col_desc = next((c for c in ("descricaoItem", "nomeServico", "descricaoServico") if c in df_cat.columns), None)

    if not col_cod or not col_desc:
        return pd.DataFrame(columns=["codigoItem", "descricaoItem"])

    df_cat = df_cat[[col_cod, col_desc]].dropna().drop_duplicates(subset=[col_cod])
    df_cat.columns = ["codigoItem", "descricaoItem"]
    df_cat["codigoItem"] = pd.to_numeric(df_cat["codigoItem"], errors="coerce")
    df_cat = df_cat.dropna(subset=["codigoItem"]).copy()
    df_cat["codigoItem"] = df_cat["codigoItem"].astype(int)
    df_cat["descricaoItem"] = df_cat["descricaoItem"].astype(str).str.strip()
    df_cat = df_cat.drop_duplicates(subset=["descricaoItem"])
    return df_cat.head(100).reset_index(drop=True)


@st.cache_data(ttl=900, show_spinner=False)
def consultar_pncp_search_atas(termo: str, apenas_federal: bool = True, tam_pagina: int = 30) -> list[dict]:
    termo_limpo = str(termo).strip()
    if len(termo_limpo) < 3 and not termo_limpo.isdigit():
        return []

    params = {
        "q": termo_limpo,
        "tipos_documento": "ata",
        "status": "vigente",
        "ordenacao": "-data",
        "pagina": 1,
        "tam_pagina": tam_pagina,
    }
    if apenas_federal:
        params["esferas"] = "F"

    try:
        resp = requests.get(
            PNCP_SEARCH_URL,
            params=params,
            headers={"accept": "application/json"},
            timeout=(8, 20),
        )
        if resp.status_code == 200:
            dados = resp.json()
            return dados.get("items") or dados.get("resultado") or []
    except requests.exceptions.RequestException:
        pass
    return []


def _montar_df_pncp_textual(termo: str, apenas_federal: bool) -> pd.DataFrame:
    itens_pncp = consultar_pncp_search_atas(termo, apenas_federal=apenas_federal, tam_pagina=50)
    linhas = []
    for it in itens_pncp:
        num_controle = str(it.get("numero_controle_pncp") or "")
        item_url = str(it.get("item_url") or "")
        cnpj = str(it.get("orgao_cnpj") or "").strip()
        ano = str(it.get("ano") or "").strip()
        seq = str(it.get("numero_sequencial") or "").strip()

        if cnpj and ano and seq:
            link_pncp = f"https://pncp.gov.br/app/atas/{cnpj}/{ano}/{seq}"
        elif item_url.startswith("/"):
            link_pncp = f"https://pncp.gov.br{item_url}"
        elif num_controle:
            link_pncp = f"https://pncp.gov.br/app/atas?q={requests.utils.quote(num_controle)}"
        else:
            link_pncp = f"https://pncp.gov.br/app/atas?q={requests.utils.quote(termo)}"

        esfera_raw = str(it.get("esfera_id") or it.get("esfera_nome") or "F").upper()
        esfera_rotulo = "Federal" if esfera_raw.startswith("F") else esfera_raw

        linhas.append(
            {
                "Nº Ata": str(it.get("title") or it.get("numero_ata") or num_controle or "S/N"),
                "UASG Gerenciadora": str(it.get("unidade_codigo") or "—"),
                "Órgão / Unidade": str(it.get("orgao_nome") or it.get("unidade_nome") or "—"),
                "UF": str(it.get("uf") or "N/I"),
                "Esfera": esfera_rotulo,
                "Item / Descrição": str(it.get("description") or termo),
                "Fornecedor": str(it.get("fornecedor_nome") or "Consultar na Ata PNCP"),
                "Valor Unit. (R$)": pd.to_numeric(it.get("valor_unitario"), errors="coerce"),
                "Limite Carona": 0.0,
                "Saldo Carona": 0.0,
                "Vigência Fim": str(it.get("data_fim_vigencia") or it.get("data_vigencia_fim") or "")[:10],
                "Baixar Ata (PNCP)": link_pncp,
            }
        )
    return pd.DataFrame(linhas)


@st.cache_data(ttl=1800, show_spinner="Buscando atas vigentes e verificando saldo para carona...")
def buscar_atas_para_adesao(selecao, tipo_item: str, apenas_federal: bool = True) -> pd.DataFrame:
    if isinstance(selecao, dict):
        origem = selecao.get("origem")
        if origem in ("PNCP", "PNCP_TERMO"):
            return _montar_df_pncp_textual(selecao.get("termo", ""), apenas_federal)
        codigo_item = int(selecao["codigo"])
    else:
        codigo_item = int(selecao)

    hoje = date.today()
    dt_min = (hoje - timedelta(days=730)).strftime("%Y-%m-%d")
    dt_max = hoje.strftime("%Y-%m-%d")

    sessao = criar_sessao_http()
    params_arp = {
        "codigoItem": codigo_item,
        "dataVigenciaInicialMin": dt_min,
        "dataVigenciaInicialMax": dt_max,
    }
    if tipo_item == "Serviço":
        params_arp["tipoItem"] = "S"

    registros, status, _ = consultar_paginas(
        sessao,
        "/modulo-arp/2_consultarARPItem",
        params_arp,
        tamanho_pagina=250,
    )

    if status != 200 or not registros:
        return pd.DataFrame()

    linhas = []
    for reg in registros:
        if reg.get("itemExcluido") is True:
            continue

        max_adesao = float(reg.get("maximoAdesao") or 0)
        if max_adesao <= 0:
            continue

        dt_fim_str = str(reg.get("dataVigenciaFinal") or "")[:10]
        if dt_fim_str:
            try:
                if date.fromisoformat(dt_fim_str) < hoje:
                    continue
            except ValueError:
                pass

        uasg = str(reg.get("codigoUnidadeGerenciadora") or "").strip().zfill(6)
        info_uasg = consultar_info_uasg(uasg)
        esfera = consultar_esfera_orgao(info_uasg.get("codigoOrgao"))

        if apenas_federal and esfera != "F":
            continue

        num_ata = str(reg.get("numeroAtaRegistroPreco") or "").strip()
        num_item = int(reg.get("numeroItem") or 1)
        saldo_real = consultar_saldo_carona(num_ata, uasg, num_item, max_adesao)
        if saldo_real <= 0:
            continue

        link_pncp = consultar_link_ata_pncp(num_ata, uasg)

        linhas.append(
            {
                "Nº Ata": num_ata,
                "UASG Gerenciadora": uasg,
                "Órgão / Unidade": reg.get("nomeUnidadeGerenciadora") or info_uasg["nomeUasg"],
                "UF": info_uasg["siglaUf"],
                "Esfera": "Federal" if esfera == "F" else esfera,
                "Item / Descrição": reg.get("descricaoItem") or f"Item {codigo_item}",
                "Fornecedor": reg.get("nomeRazaoSocialFornecedor") or reg.get("niFornecedor") or "—",
                "Valor Unit. (R$)": float(reg.get("valorUnitario") or 0.0),
                "Limite Carona": max_adesao,
                "Saldo Carona": saldo_real,
                "Vigência Fim": dt_fim_str,
                "Baixar Ata (PNCP)": link_pncp,
            }
        )

    if not linhas:
        return pd.DataFrame()

    df_res = pd.DataFrame(linhas).sort_values(
        by=["Valor Unit. (R$)", "Saldo Carona"], ascending=[True, False]
    )
    return df_res.reset_index(drop=True)


# ==============================================================================
# ETAPA 4: PESQUISA DE PREÇOS AUTOMÁTICA (IN 65/2021) E PGC
# ==============================================================================
@st.cache_data(ttl=3600, show_spinner=False)
def pesquisar_precos_comprasnet(tipo_item: str, codigo_catalogo: int) -> pd.DataFrame:
    hoje = date.today()
    dt_ini = (hoje - timedelta(days=365)).strftime("%Y-%m-%d")
    dt_fim = hoje.strftime("%Y-%m-%d")

    if tipo_item == "Material":
        url = f"{BASE_URL}/modulo-pesquisa-preco/1_consultarMaterial"
        params = {
            "pagina": 1,
            "tamanhoPagina": 100,
            "tipo": "codigoItemCatalogo",
            "codigo": str(codigo_catalogo),
            "dataCompraInicio": dt_ini,
            "dataCompraFim": dt_fim,
        }
    else:
        url = f"{BASE_URL}/modulo-pesquisa-preco/3_consultarServico"
        params = {
            "pagina": 1,
            "tamanhoPagina": 100,
            "codigoItemCatalogo": int(codigo_catalogo),
            "dataCompraInicio": dt_ini,
            "dataCompraFim": dt_fim,
        }

    sessao = criar_sessao_http()
    try:
        resp = sessao.get(url, params=params, headers={"accept": "*/*"}, timeout=(8, 25))
        if resp.status_code == 200:
            return pd.DataFrame(resp.json().get("resultado", []) or [])
    except requests.exceptions.RequestException:
        pass
    return pd.DataFrame()


@st.cache_data(ttl=21600, show_spinner=False)
def consultar_pgc_hnbra(ano_pca: int) -> pd.DataFrame:
    sessao = criar_sessao_http()
    registros, status, _ = consultar_paginas(
        sessao,
        "/modulo-pgc/1_consultarPgcDetalhe",
        {
            "orgao": UASG_PADRAO,
            "anoPcaProjetoCompra": int(ano_pca),
            "codigoUasg": UASG_PADRAO,
        },
        tamanho_pagina=200,
        timeout_leitura=25,
    )
    if status == 200 and registros:
        return pd.DataFrame(registros)
    return pd.DataFrame()


def limpar_cache_licitacoes():
    """Limpa somente o cache das consultas de Licitações e Contratos."""
    carregar_contratacoes.clear()
    consultar_detalhe_compra.clear()
    buscar_catalogo_item.clear()
    buscar_atas_para_adesao.clear()