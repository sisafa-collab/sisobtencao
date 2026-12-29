import pandas as pd
import streamlit as st

from core.api_comprasnet import (
    COLUNAS_CONTRATACOES,
    UASG_PADRAO,
    buscar_atas_para_adesao,
    buscar_catalogo_item,
    carregar_contratacoes,
    carregar_geojson_brasil,
    carregar_itens_por_compras,
    limpar_cache_licitacoes,
)

try:
    import plotly.express as px
    TEM_PLOTLY = True
except ImportError:
    TEM_PLOTLY = False


def _limpar_busca_arp():
    for chave in ("arp_termo_busca", "arp_sel_catalogo", "df_adesoes_resultado"):
        st.session_state.pop(chave, None)


def render_licitacoes(usuario: dict):
    st.title(f"⚖️ VIGIA NAVAL — Licitações e Contratos (UG {UASG_PADRAO})")

    with st.sidebar:
        st.divider()
        st.subheader("⚙️ Compras.gov.br / PNCP")
        anos = st.selectbox(
            "Período de consulta",
            [1, 2, 3],
            index=0,
            format_func=lambda x: f"Últimos {x} ano(s)",
            key="lic_anos",
        )
        if st.button("🔄 Atualizar contratações agora", width="stretch", key="lic_btn_atualizar"):
            limpar_cache_licitacoes()
            st.session_state.pop("ids_busca_itens", None)
            st.session_state.pop("df_adesoes_resultado", None)
            st.rerun()

    aba_dem_lic, aba_sit_proc, aba_est_lic, aba_chat_lic = st.tabs([
        "Gerenciamento da demanda",
        "Situação dos processos",
        "Estatísticas e indicadores",
        "Chat",
    ])

    # ------------------------------------------------------------------
    # ABA 1: GERENCIAMENTO DA DEMANDA
    # ------------------------------------------------------------------
    with aba_dem_lic:
        st.subheader("Fila de Publicação — Demandas Aprovadas pela Obtenção")
        st.info(
            "As demandas aprovadas com NUP gerado (Adesão, Dispensa, Inexigibilidade ou SRP) "
            "serão exibidas aqui assim que a integração com a aba `demandas` e o perfil Obtenção for concluída."
        )

    # ------------------------------------------------------------------
    # ABA 2: SITUAÇÃO DOS PROCESSOS (TODO O SISOBTENÇÃO REAPROVEITADO)
    # ------------------------------------------------------------------
    with aba_sit_proc:
        df, ultima_sync, avisos_cont = carregar_contratacoes(UASG_PADRAO, anos)

        if ultima_sync:
            st.caption(f"Contratações sincronizadas em: **{ultima_sync}** (Cache ativo por 6h)")

        if avisos_cont:
            with st.expander("⚠️ Avisos na consulta de contratações", expanded=False):
                for av in set(avisos_cont):
                    st.warning(av)

        if not df.empty:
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
        else:
            df_disp = pd.DataFrame()

        sub_disp, sub_itens, sub_geral, sub_adesao = st.tabs([
            f"⚡ Dispensas c/ Disputa ({len(df_disp)})",
            "📦 Itens e Vencedores",
            f"🏛️ Todas as Contratações ({len(df)})",
            "🤝 Adesão (ARPs)",
        ])

        # ---- SUB-ABA 1: DISPENSAS COM DISPUTA ----
        with sub_disp:
            st.subheader("Aviso de Contratação Direta — Dispensa Com Disputa")
            if df.empty:
                st.warning("Nenhuma contratação encontrada para a UG e período selecionados.")
            elif df_disp.empty:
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

                filtro_st = st.radio(
                    "Filtrar dispensas:",
                    ["Todos", "🟡 Em andamento", "🟢 Encerrada"],
                    horizontal=True,
                    key="lic_filtro_disp_st",
                )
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

        # ---- SUB-ABA 2: ITENS E VENCEDORES ----
        with sub_itens:
            st.subheader("Itens Licitados, Valores Homologados e Empresas Vencedoras")
            if df.empty:
                st.warning("Nenhuma contratação carregada para consultar itens.")
            else:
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

                if st.button(
                    "🔍 Carregar Itens e Vencedores da Seleção",
                    type="primary",
                    disabled=(len(ids_alvo) == 0),
                    key="lic_btn_carregar_itens",
                ):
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

        # ---- SUB-ABA 3: TODAS AS CONTRATAÇÕES ----
        with sub_geral:
            st.subheader("Base Consolidada de Contratações (20 Colunas)")
            if df.empty:
                st.warning("Nenhuma contratação encontrada para o período selecionado.")
            else:
                st.dataframe(df[COLUNAS_CONTRATACOES], width="stretch", hide_index=True)

                csv_geral = df[COLUNAS_CONTRATACOES].to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
                st.download_button(
                    "📥 Baixar Base de Contratações (CSV)",
                    data=csv_geral,
                    file_name=f"contratacoes_ug_{UASG_PADRAO}.csv",
                    mime="text/csv",
                )

        # ---- SUB-ABA 4: BUSCADOR DE ADESÕES (ARPs) ----
        with sub_adesao:
            st.subheader("🤝 Encontrar Atas de Registro de Preços para carona")
            st.caption("Selecione primeiro se deseja pesquisar um Material (CATMAT) ou um Serviço (CATSER).")

            tipo_item_arp = st.selectbox(
                "1️⃣ Tipo de item:",
                ["", "Material", "Serviço"],
                format_func=lambda x: "Selecione Material ou Serviço..." if x == "" else x,
                key="arp_tipo_item",
                on_change=_limpar_busca_arp,
            )

            if tipo_item_arp:
                catalogo_nome = "CATMAT" if tipo_item_arp == "Material" else "CATSER"
                exemplo_busca = (
                    "Ex: SERINGA, LUVA, DERMA, DIPIRONA ou código CATMAT..."
                    if tipo_item_arp == "Material"
                    else "Ex: LIMPEZA, VIGILANCIA, MANUTENCAO ou código CATSER..."
                )

                termo_arp = st.text_input(
                    f"2️⃣ Pesquisar {tipo_item_arp.lower()} ({catalogo_nome}) — digite ao menos 3 letras ou o código:",
                    placeholder=exemplo_busca,
                    key="arp_termo_busca",
                )

                apenas_federal = st.checkbox(
                    "Buscar somente atas da esfera federal",
                    value=True,
                    key="arp_apenas_federal",
                )

                selecao_arp = None
                termo_arp_limpo = termo_arp.strip() if termo_arp else ""

                if len(termo_arp_limpo) >= 3 or termo_arp_limpo.isdigit():
                    with st.spinner(f"Consultando catálogo oficial {catalogo_nome}..."):
                        df_cat_arp = buscar_catalogo_item(tipo_item_arp, termo_arp_limpo)

                    if not df_cat_arp.empty:
                        mapa_desc_codigo = dict(
                            zip(df_cat_arp["descricaoItem"], df_cat_arp["codigoItem"])
                        )
                        sel_cat = st.selectbox(
                            f"3️⃣ Selecione o {tipo_item_arp.lower()} ({len(df_cat_arp)} encontrado(s)):",
                            list(mapa_desc_codigo.keys()),
                            key="arp_sel_catalogo",
                        )
                        selecao_arp = {"origem": "CATALOGO", "codigo": int(mapa_desc_codigo[sel_cat])}
                    else:
                        st.selectbox(
                            f"3️⃣ Selecione o {tipo_item_arp.lower()}:",
                            [f"Busca direta no PNCP pelo termo: '{termo_arp_limpo}'"],
                            disabled=True,
                            key="arp_sel_catalogo_pncp",
                        )
                        st.info(
                            f"Nenhum item exato no {catalogo_nome} para '{termo_arp_limpo}'. Ao clicar no botão abaixo, a busca será feita diretamente nas atas vigentes do PNCP."
                        )
                        selecao_arp = {"origem": "PNCP_TERMO", "termo": termo_arp_limpo}
                else:
                    st.selectbox(
                        f"3️⃣ Selecione o {tipo_item_arp.lower()}:",
                        [f"Digite ao menos 3 letras (ou o código {catalogo_nome}) acima e pressione Enter..."],
                        disabled=True,
                        key="arp_sel_catalogo_aguardando",
                    )

                if st.button(
                    "🚀 Buscar Atas Vigentes para Adesão",
                    type="primary",
                    disabled=(selecao_arp is None),
                    width="stretch",
                    key="btn_buscar_arp",
                ):
                    st.session_state["df_adesoes_resultado"] = buscar_atas_para_adesao(
                        selecao_arp, tipo_item_arp, apenas_federal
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

    # ------------------------------------------------------------------
    # ABA 3 E ABA 4
    # ------------------------------------------------------------------
    with aba_est_lic:
        st.subheader("Estatísticas e indicadores")
        st.caption("Módulo em construção.")

    with aba_chat_lic:
        st.subheader("Chat do processo")
        st.caption("Módulo em construção.")