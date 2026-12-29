import base64
import os
import unicodedata
import pandas as pd
import streamlit as st

from modulos.demandante import render_demandante
from modulos.licitacoes import render_licitacoes
from modulos.material import render_material

st.set_page_config(page_title="VIGIA NAVAL — HNBra", layout="wide")

SHEET_ID_PADRAO = "1Dg-4CeSPhxp6A4fBtdDvX3kE0uzyHP84bRghrJq5oR8"

MODULOS_DISPONIVEIS = {
    "SETOR DEMANDANTE": "Setor demandante",
    "MATERIAL": "Material",
    "LICITACOES E CONTRATOS": "Licitações e contratos",
}


def normalizar_chave(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ASCII", "ignore").decode("ASCII")
    return " ".join(s.upper().strip().split())


def limpar_nip(valor) -> str:
    txt = str(valor or "").strip()
    if txt.endswith(".0"):
        txt = txt[:-2]
    return "".join(ch for ch in txt if ch.isdigit())


def para_bool(valor) -> bool:
    return normalizar_chave(str(valor)) in ("TRUE", "VERDADEIRO", "SIM", "S", "1")


def aplicar_fundo_login(caminho_img: str = "LOGO-VIGIA-NAVAL.png"):
    if not os.path.exists(caminho_img):
        return
    with open(caminho_img, "rb") as img:
        b64 = base64.b64encode(img.read()).decode()
    st.markdown(
        f"""
        <style>
        .stApp {{
            background-image: linear-gradient(rgba(10, 15, 25, 0.72), rgba(10, 15, 25, 0.85)),
                              url("data:image/png;base64,{b64}");
            background-size: cover;
            background-position: center;
            background-attachment: fixed;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(ttl=300, show_spinner=False)
def carregar_usuarios_sheets() -> pd.DataFrame:
    if "gcp_service_account" not in st.secrets:
        raise RuntimeError(
            "Configure [gcp_service_account] e SHEET_ID em Settings → Secrets no Streamlit Cloud."
        )
    import gspread
    from google.oauth2.service_account import Credentials

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(
        dict(st.secrets["gcp_service_account"]), scopes=scopes
    )
    client = gspread.authorize(creds)
    sheet_id = str(st.secrets.get("SHEET_ID", SHEET_ID_PADRAO)).strip()
    sh = client.open_by_key(sheet_id)
    aba = sh.worksheet("usuarios")
    return pd.DataFrame(aba.get_all_records())


def tela_login():
    aplicar_fundo_login("LOGO-VIGIA-NAVAL.png")
    _, col_l, _ = st.columns([1, 1.2, 1])
    with col_l:
        st.title("🛡️ VIGIA NAVAL")
        st.caption("Hospital Naval de Brasília — UG 787700")
        with st.form("form_login_vigia"):
            nip_in = st.text_input("NIP:")
            senha_in = st.text_input("Senha:", type="password")
            entrar = st.form_submit_button("Entrar", type="primary", width="stretch")

        if entrar:
            try:
                df_u = carregar_usuarios_sheets()
                if df_u.empty:
                    st.error("A aba 'usuarios' está vazia.")
                    return

                nip_alvo = limpar_nip(nip_in)
                df_u["_nip_norm"] = df_u["nip"].apply(limpar_nip)
                df_u["_senha_norm"] = df_u["senha"].astype(str).str.strip()

                match = df_u[
                    (df_u["_nip_norm"] == nip_alvo)
                    & (df_u["_senha_norm"] == senha_in.strip())
                ]
                if match.empty:
                    st.error("NIP ou senha inválidos.")
                    return

                row = match.iloc[0]
                if "ativo" in df_u.columns and not para_bool(row.get("ativo", True)):
                    st.error("Usuário inativo. Procure o administrador do sistema.")
                    return

                perfil_norm = normalizar_chave(row.get("perfil", ""))
                st.session_state["usuario_logado"] = {
                    "nip": row["_nip_norm"],
                    "posto_grade": str(row.get("posto_grade", "")).strip(),
                    "nome": str(row.get("nome", "")).strip(),
                    "setor": str(row.get("setor", "")).strip(),
                    "perfil_raw": str(row.get("perfil", "")).strip(),
                    "perfil_norm": perfil_norm,
                }
                if perfil_norm in MODULOS_DISPONIVEIS:
                    st.session_state["modulo_ativo"] = perfil_norm
                elif perfil_norm == "ADMIN":
                    st.session_state["modulo_ativo"] = "LICITACOES E CONTRATOS"
                else:
                    st.session_state["modulo_ativo"] = perfil_norm
                st.rerun()
            except Exception as exc:
                st.error(f"Erro ao autenticar: {exc}")


# ==============================================================================
# EXECUÇÃO PRINCIPAL
# ==============================================================================
if "usuario_logado" not in st.session_state:
    tela_login()
    st.stop()

user = st.session_state["usuario_logado"]

with st.sidebar:
    st.success(
        f"**{user['posto_grade']} {user['nome']}**\n\n"
        f"Setor: `{user['setor']}`  \n"
        f"Perfil: `{user['perfil_raw']}`"
    )
    if user["perfil_norm"] == "ADMIN":
        chaves_mod = list(MODULOS_DISPONIVEIS.keys())
        idx_atual = chaves_mod.index(st.session_state["modulo_ativo"]) if st.session_state["modulo_ativo"] in chaves_mod else 0
        st.session_state["modulo_ativo"] = st.selectbox(
            "Trocar módulo (ADMIN):",
            chaves_mod,
            index=idx_atual,
            format_func=lambda k: MODULOS_DISPONIVEIS[k],
            key="admin_sel_modulo",
        )
    if st.button("Sair", width="stretch", key="btn_sair"):
        st.session_state.pop("usuario_logado", None)
        st.session_state.pop("modulo_ativo", None)
        st.rerun()

modulo_ativo = st.session_state.get("modulo_ativo", "")

if modulo_ativo == "LICITACOES E CONTRATOS":
    render_licitacoes(user)
elif modulo_ativo == "MATERIAL":
    render_material(user)
elif modulo_ativo == "SETOR DEMANDANTE":
    render_demandante(user)
else:
    st.info(f"O módulo **{user['perfil_raw']}** ainda não foi ativado nesta versão do VIGIA NAVAL.")