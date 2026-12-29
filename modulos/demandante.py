from datetime import date
import pandas as pd
import streamlit as st

from core.api_comprasnet import (
    UASG_PADRAO,
    buscar_catalogo_item,
    consultar_pgc_hnbra,
    pesquisar_precos_comprasnet,
)


def render_demandante(usuario: dict):
    st.title(f"📝 VIGIA NAVAL — Setor Demandante ({usuario['setor']})")
    aba_dem, aba_orc, aba_est, aba_chat = st.tabs([
        "Gerenciamento da demanda",
        "Situação financeiro-orçamentária",
        "Estatísticas e indicadores",
        "Chat",
    ])

    with aba_dem:
        col_top1, col_top2 = st.columns([3, 1])
        with col_top1:
            st.subheader("Nova demanda (com pesquisa de preços automática)")
        with col_top2:
            st.link_button(
                "🤝 Buscador de adesões",
                "https://consulta-adesoes.streamlit.app/",
                width="stretch",
            )

        tipo_dem = st.selectbox("1️⃣ Tipo de item:", ["Material", "Serviço"], key="dem_tipo")
        catalogo_nome = "CATMAT" if tipo_dem == "Material" else "CATSER"
        termo_dem = st.text_input(
            f"2️⃣ Pesquisar no {catalogo_nome} (ao menos 3 letras ou código):",
            key="dem_termo",
        )

        codigo_selecionado = None
        descricao_selecionada = ""
        termo_limpo = termo_dem.strip()
        if len(termo_limpo) >= 3 or termo_limpo.isdigit():
            with st.spinner(f"Consultando {catalogo_nome}..."):
                df_cat = buscar_catalogo_item(tipo_dem, termo_limpo)
            if not df_cat.empty:
                mapa_desc = dict(zip(df_cat["descricaoItem"], df_cat["codigoItem"]))
                descricao_selecionada = st.selectbox(
                    f"3️⃣ Selecione o item ({len(df_cat)} encontrado(s)):",
                    list(mapa_desc.keys()),
                    key="dem_sel_cat",
                )
                codigo_selecionado = int(mapa_desc[descricao_selecionada])
            elif termo_limpo.isdigit():
                codigo_selecionado = int(termo_limpo)
                descricao_selecionada = f"Item {catalogo_nome} {codigo_selecionado}"
            else:
                st.warning(f"Nenhum item encontrado no {catalogo_nome} para '{termo_limpo}'.")

        if st.button(
            "🔎 Executar pesquisa de preços automática (últimos 12 meses)",
            type="primary",
            disabled=(codigo_selecionado is None),
            key="dem_btn_pesq",
        ):
            with st.spinner("Consultando preços praticados no Compras.gov.br (IN 65/2021)..."):
                df_p = pesquisar_precos_comprasnet(tipo_dem, int(codigo_selecionado))
            st.session_state["dem_pesquisa_atual"] = {
                "codigo": codigo_selecionado,
                "descricao": descricao_selecionada,
                "tipo": tipo_dem,
                "df": df_p,
            }

        pesq = st.session_state.get("dem_pesquisa_atual")
        mediana_val = 0.0
        qtd_fontes = 0
        if pesq and pesq["codigo"] == codigo_selecionado:
            df_p = pesq["df"]
            if df_p.empty:
                st.warning("Nenhum preço praticado encontrado nos últimos 12 meses para este código.")
            else:
                precos = pd.to_numeric(df_p["precoUnitario"], errors="coerce").dropna()
                if not precos.empty:
                    mediana_val = float(precos.median())
                    qtd_fontes = int(len(precos))
                    c1, c2, c3, c4 = st.columns(4)
                    c1.metric("Fontes coletadas", qtd_fontes)
                    c2.metric("Mediana (IN 65)", f"R$ {mediana_val:,.2f}")
                    c3.metric("Média", f"R$ {precos.mean():,.2f}")
                    c4.metric("Menor Preço", f"R$ {precos.min():,.2f}")
                cols_p = [
                    c for c in ("dataCompra", "precoUnitario", "quantidade", "nomeFornecedor", "nomeUasg", "estado")
                    if c in df_p.columns
                ]
                st.dataframe(df_p[cols_p], width="stretch", hide_index=True)

        with st.expander(f"📋 Consultar PGC / PCA da UG {UASG_PADRAO}"):
            ano_pca = st.number_input("Ano do PCA:", value=date.today().year, step=1, key="dem_ano_pca")
            if st.button("Carregar PGC", key="dem_btn_pgc"):
                with st.spinner("Consultando PGC..."):
                    df_pgc = consultar_pgc_hnbra(int(ano_pca))
                if df_pgc.empty:
                    st.info(f"Nenhum registro no PGC para {ano_pca}.")
                else:
                    st.dataframe(df_pgc, width="stretch", hide_index=True)

        st.divider()
        with st.form("dem_form_nova"):
            st.markdown("#### Registrar demanda (prévia antes de salvar na planilha)")
            f1, f2, f3 = st.columns(3)
            qtd_sol = f1.number_input("Quantidade:", min_value=1.0, step=1.0, value=1.0)
            unidade = f2.text_input("Unidade de medida:", value="UN")
            forma = f3.selectbox(
                "Forma de contratação:",
                ["Adesão", "Dispensa Eletrônica", "Dispensa sem Disputa", "Inexigibilidade", "SRP"],
            )
            cod_pgc = st.text_input("Código / Referência PGC:")
            justificativa = st.text_area("Justificativa e memória de consumo:")
            enviar = st.form_submit_button("💾 Preparar demanda para envio", type="primary")
            if enviar:
                if codigo_selecionado is None:
                    st.warning("Selecione primeiro um item no catálogo CATMAT/CATSER.")
                else:
                    st.success("Demanda estruturada e pronta para gravação na aba `demandas`.")
                    st.json({
                        "setor_solicitante": usuario["setor"],
                        "nip_solicitante": usuario["nip"],
                        "tipo_item": tipo_dem,
                        "codigo_catalogo": codigo_selecionado,
                        "descricao_item": descricao_selecionada,
                        "quantidade_solicitada": qtd_sol,
                        "unidade_medida": unidade,
                        "forma_contratacao": forma,
                        "codigo_pgc": cod_pgc,
                        "qtd_fontes_pesquisa": qtd_fontes,
                        "valor_unitario_estimado": round(mediana_val, 2),
                        "valor_total_estimado": round(mediana_val * qtd_sol, 2),
                        "justificativa": justificativa,
                    })

    with aba_orc:
        st.subheader(f"Situação financeiro-orçamentária — Setor {usuario['setor']}")
        st.info("Os empenhos e documentos financeiros exibidos aqui serão filtrados exclusivamente pelo setor do militar logado.")

    with aba_est:
        st.subheader("Estatísticas e indicadores")
        st.caption("Módulo em construção.")

    with aba_chat:
        st.subheader("Chat do processo")
        st.caption("Módulo em construção.")