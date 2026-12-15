from datetime import date, timedelta
import time
import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Processos UG 787700 - Compras.gov.br", layout="wide")
st.title("Consulta de Processos — API Dados Abertos Compras.gov.br")

BASE_URL = "https://dadosabertos.compras.gov.br"

# Códigos da Seção 10.1 do Manual (Indicadores de Modalidade da Compra)
MODALIDADES_PNCP = {
    5: "05 - Pregão",
    6: "06 - Dispensa de Licitação",
    7: "07 - Inexigibilidade de Licitação",
    3: "03 - Concorrência",
    12: "12 - Credenciamento",
    1: "01 - Convite",
    2: "02 - Tomada de Preços",
    4: "04 - Concorrência Internacional",
    20: "20 - Concurso",
    22: "22 - Tomada de Preços (Técnica e Preço)",
    33: "33 - Concorrência (Técnica e Preço)",
    44: "44 - Concorrência Internacional (Técnica e Preço)",
    57: "57 - Convênio",
}


def fatiar_anos(inicio: date, fim: date, max_dias: int = 364):
    """Divide períodos maiores que 1 ano para respeitar o limite de 365 dias do Módulo Legado."""
    janelas = []
    atual = inicio
    while atual <= fim:
        limite = min(atual + timedelta(days=max_dias), fim)
        janelas.append((atual, limite))
        atual = limite + timedelta(days=1)
    return janelas


@st.cache_data(ttl=1800, show_spinner=False)
def consultar_todas_paginas(endpoint: str, params_base: dict) -> list:
    """Percorre todas as páginas até paginasRestantes == 0."""
    registros = []
    pagina = 1
    headers = {"accept": "*/*"}

    while True:
        params = {**params_base, "pagina": pagina, "tamanhoPagina": 500}
        resp = requests.get(f"{BASE_URL}{endpoint}", params=params, headers=headers, timeout=30)

        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code} em {resp.url} -> {resp.text[:300]}")

        payload = resp.json()
        lote = payload.get("resultado", [])
        if not lote:
            break

        registros.extend(lote)
        if payload.get("paginasRestantes", 0) <= 0:
            break

        pagina += 1
        time.sleep(0.2)

    return registros


col1, col2, col3, col4 = st.columns([1.2, 1, 1, 1.5])
uasg = col1.text_input("Código UASG / UG", value="787700")
data_ini = col2.date_input("Data Inicial", value=date(2025, 1, 1), format="DD/MM/YYYY")
data_fim = col3.date_input("Data Final", value=date.today(), format="DD/MM/YYYY")
fonte = col4.selectbox(
    "Módulo da API (Manual v2.0)",
    [
        "Contratações PNCP (Lei 14.133/2021)",
        "Licitações (Módulo Legado - todas as modalidades)",
        "Contratos da UG (Módulo Contratos)",
    ],
)

modalidades_sel = []
if fonte == "Contratações PNCP (Lei 14.133/2021)":
    modalidades_sel = st.multiselect(
        "Modalidades a varrer automaticamente (Seção 10.1)",
        options=list(MODALIDADES_PNCP.keys()),
        default=[5, 6, 7, 3, 12],
        format_func=lambda k: MODALIDADES_PNCP[k],
    )

if st.button("Buscar todos os processos da UG", type="primary"):
    if data_ini > data_fim:
        st.error("A data inicial deve ser menor ou igual à data final.")
        st.stop()

    todos_registros = []
    status = st.empty()

    try:
        if fonte == "Contratações PNCP (Lei 14.133/2021)":
            if not modalidades_sel:
                st.warning("Selecione ao menos uma modalidade.")
                st.stop()

            for mod in modalidades_sel:
                status.info(f"Consultando {MODALIDADES_PNCP[mod]}...")
                itens = consultar_todas_paginas(
                    "/modulo-contratacoes/1_consultarContratacoes_PNCP_14133",
                    {
                        "unidadeOrgaoCodigoUnidade": str(uasg).strip(),
                        "dataPublicacaoPncpInicial": data_ini.strftime("%Y-%m-%d"),
                        "dataPublicacaoPncpFinal": data_fim.strftime("%Y-%m-%d"),
                        "codigoModalidade": mod,
                    },
                )
                todos_registros.extend(itens)

        elif fonte == "Licitações (Módulo Legado - todas as modalidades)":
            janelas = fatiar_anos(data_ini, data_fim, max_dias=364)
            for idx, (ini_j, fim_j) in enumerate(janelas, start=1):
                status.info(f"Consultando janela {idx}/{len(janelas)} ({ini_j} a {fim_j})...")
                itens = consultar_todas_paginas(
                    "/modulo-legado/1_consultarLicitacao",
                    {
                        "uasg": int(uasg),
                        "data_publicacao_inicial": ini_j.strftime("%Y-%m-%d"),
                        "data_publicacao_final": fim_j.strftime("%Y-%m-%d"),
                    },
                )
                todos_registros.extend(itens)

        else:
            status.info("Consultando contratos vigentes no período...")
            todos_registros = consultar_todas_paginas(
                "/modulo-contratos/1_consultarContratos",
                {
                    "codigoUnidadeGestora": int(uasg),
                    "dataVigenciaInicialMin": data_ini.strftime("%Y-%m-%d"),
                    "dataVigenciaInicialMax": data_fim.strftime("%Y-%m-%d"),
                },
            )

        status.empty()

        if todos_registros:
            df = pd.DataFrame(todos_registros)
            st.success(f"Total encontrado: {len(df)} registro(s) para a UG {uasg}.")

            # Filtro rápido por número de processo ou objeto na própria tela
            busca = st.text_input("Filtrar na tabela (por número do processo, objeto, modalidade...):")
            if busca:
                mask = df.astype(str).apply(lambda col: col.str.contains(busca, case=False, na=False)).any(axis=1)
                df_exibir = df[mask]
            else:
                df_exibir = df

            st.dataframe(df_exibir, use_container_width=True)

            csv = df_exibir.to_csv(index=False).encode("utf-8-sig")
            st.download_button("Baixar resultado em CSV", data=csv, file_name=f"processos_ug_{uasg}.csv", mime="text/csv")
        else:
            st.info("Nenhum processo retornado para a UG e período informados.")

    except Exception as e:
        status.empty()
        st.error(f"Erro ao consultar a API: {e}")