from datetime import date
import io
import pandas as pd
import streamlit as st


def ler_posicao_sistoque(uploaded_file) -> pd.DataFrame:
    """Lê INVENT_87700_HNBRA.xls (CSV separado por ';' em latin-1)."""
    raw = uploaded_file.getvalue()
    df = pd.read_csv(io.BytesIO(raw), sep=";", encoding="latin-1", dtype=str)
    df.columns = [c.strip() for c in df.columns]
    for col in ("QUANTIDADE", "PRECO_MEDIO", "PRECO_TOTAL"):
        if col in df.columns:
            df[col] = (
                df[col]
                .astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
    df["DATA_CARGA"] = date.today().strftime("%Y-%m-%d")
    return df


def ler_e_compilar_consumo_sistoque(uploaded_files) -> pd.DataFrame:
    """Compila múltiplos arquivos de consumo (01-10.xls, 11-20.xls, ...) em TSV."""
    frames = []
    for f in uploaded_files:
        raw = f.getvalue()
        df_tmp = pd.read_csv(io.BytesIO(raw), sep="\t", encoding="latin-1", dtype=str)
        df_tmp.columns = [c.strip() for c in df_tmp.columns]
        if "Quantidade" in df_tmp.columns:
            df_tmp["Quantidade"] = (
                df_tmp["Quantidade"]
                .astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )
            df_tmp["Quantidade"] = pd.to_numeric(df_tmp["Quantidade"], errors="coerce").fillna(0.0)
        if "Valor Total" in df_tmp.columns:
            df_tmp["Valor Total"] = (
                df_tmp["Valor Total"]
                .astype(str)
                .str.replace("R$", "", regex=False)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
                .str.strip()
            )
            df_tmp["Valor Total"] = pd.to_numeric(df_tmp["Valor Total"], errors="coerce").fillna(0.0)
        df_tmp["ARQUIVO_ORIGEM"] = f.name
        frames.append(df_tmp)

    if not frames:
        return pd.DataFrame()
    df_final = pd.concat(frames, ignore_index=True)
    cols_dedup = [c for c in ("PI", "Data", "Código CECO", "Quantidade", "Valor Total") if c in df_final.columns]
    if cols_dedup:
        df_final = df_final.drop_duplicates(subset=cols_dedup)
    return df_final


def render_material(usuario: dict):
    st.title("📦 VIGIA NAVAL — Setor de Material (SISTOQUE)")
    aba_pos, aba_cons = st.tabs(["📊 Posição atual do estoque", "📈 Cadastre o consumo"])

    with aba_pos:
        arq_pos = st.file_uploader(
            "Envie o arquivo de posição atual (INVENT_87700_HNBRA.xls):",
            type=["xls", "csv", "txt"],
            key="mat_up_pos",
        )
        if arq_pos:
            df_pos = ler_posicao_sistoque(arq_pos)
            valor_total = df_pos["PRECO_TOTAL"].sum() if "PRECO_TOTAL" in df_pos.columns else 0.0
            c1, c2 = st.columns(2)
            c1.metric("Itens lidos", len(df_pos))
            c2.metric("Valor total em estoque", f"R$ {valor_total:,.2f}")
            st.dataframe(df_pos.head(100), width="stretch", hide_index=True)
            csv_pos = df_pos.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
            st.download_button(
                "📥 Baixar posição tratada (CSV)",
                data=csv_pos,
                file_name="sistoque_posicao_atual.csv",
                mime="text/csv",
                key="mat_dl_pos",
            )
            st.info("Próximo passo: ligar este botão para gravar em lote na aba `sistoque_posicao_atual` do Google Sheets.")

    with aba_cons:
        arqs_cons = st.file_uploader(
            "Envie todos os arquivos de consumo (ex.: 01-10.xls, 11-20.xls, 21-30.xls):",
            type=["xls", "csv", "tsv", "txt"],
            accept_multiple_files=True,
            key="mat_up_cons",
        )
        if arqs_cons:
            df_cons = ler_e_compilar_consumo_sistoque(arqs_cons)
            tot_cons = df_cons["Valor Total"].sum() if "Valor Total" in df_cons.columns else 0.0
            setores = df_cons["Descrição CECO"].nunique() if "Descrição CECO" in df_cons.columns else 0
            c1, c2, c3 = st.columns(3)
            c1.metric("Registros compilados (s/ duplicidades)", len(df_cons))
            c2.metric("Centros de custo (CECO)", setores)
            c3.metric("Valor total consumido", f"R$ {tot_cons:,.2f}")
            st.dataframe(df_cons.head(100), width="stretch", hide_index=True)
            csv_cons = df_cons.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
            st.download_button(
                "📥 Baixar consumo compilado (CSV)",
                data=csv_cons,
                file_name="sistoque_consumo_compilado.csv",
                mime="text/csv",
                key="mat_dl_cons",
            )
            st.info("Próximo passo: ligar este botão para gravar em lote na aba `sistoque_consumo` do Google Sheets.")