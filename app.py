import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Teste API Transparência - UG 787700", layout="wide")
st.title("Consulta API Portal da Transparência — Licitações")

# Ideal: guardar em .streamlit/secrets.toml como CHAVE_API_DADOS = "..."
# Se quiser testar rápido sem secrets, pode colocar a chave direto na string abaixo
chave_api = st.secrets.get("CHAVE_API_DADOS", "d9b6ffaeccee5b8e21d0eb19ceba8ab8")

col1, col2, col3, col4 = st.columns(4)
data_inicial = col1.text_input("Data Inicial (DD/MM/AAAA)", value="01/01/2024")
data_final = col2.text_input("Data Final (DD/MM/AAAA)", value="31/12/2026")
codigo_orgao = col3.text_input("Código Órgão / UG", value="787700")
pagina = col4.number_input("Página", min_value=1, value=1, step=1)

url = "https://api.portaldatransparencia.gov.br/api-de-dados/licitacoes"
params = {
    "dataInicial": data_inicial,
    "dataFinal": data_final,
    "codigoOrgao": codigo_orgao,
    "pagina": int(pagina),
}
headers = {
    "accept": "*/*",
    "chave-api-dados": chave_api,
}

if st.button("Consultar API", type="primary"):
    with st.spinner("Consultando Portal da Transparência..."):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=30)
            st.caption(f"Status HTTP: `{resp.status_code}` | URL final: `{resp.url}`")

            if resp.status_code == 200:
                dados = resp.json()

                if isinstance(dados, list) and len(dados) > 0:
                    st.success(f"Retornou {len(dados)} registro(s) nesta página.")
                    st.subheader("Tabela")
                    st.dataframe(pd.json_normalize(dados), use_container_width=True)
                elif isinstance(dados, list) and len(dados) == 0:
                    st.info("A requisição deu certo (200), mas retornou lista vazia `[]` para esses filtros.")
                else:
                    st.info("Resposta recebida em formato de objeto/dicionário.")

                st.subheader("JSON Bruto")
                st.json(dados)
            else:
                st.error(f"Erro na requisição: HTTP {resp.status_code}")
                st.text(resp.text)

        except requests.RequestException as e:
            st.error(f"Falha de conexão: {e}")