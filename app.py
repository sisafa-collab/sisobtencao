import base64
import os
import textwrap
import unicodedata
import pandas as pd
import streamlit as st

from modulos.demandante import render_demandante
from modulos.licitacoes import render_licitacoes
from modulos.material import render_material

st.set_page_config(page_title="VIGIA NAVAL", layout="wide")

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


def aplicar_tema_neon():
    css = textwrap.dedent("""
        <style>
        /* Troque só estas 2 linhas para mudar a cor neon do sistema inteiro:
           Verde SISAFA : --neon-rgb: 0, 230, 118;   --neon-texto: #dcffec;
           Ciano Naval  : --neon-rgb: 34, 211, 238;  --neon-texto: #e0faff;
           Dourado Naval: --neon-rgb: 255, 209, 102; --neon-texto: #fff6db; */
        :root {
          --neon-rgb: 0, 230, 118;
          --neon: rgb(var(--neon-rgb));
          --neon-texto: #dcffec;
          --neon-forte: rgba(var(--neon-rgb), 0.90);
          --neon-medio: rgba(var(--neon-rgb), 0.58);
          --neon-suave: rgba(var(--neon-rgb), 0.32);
          --fundo-app: #08111c;
        }
        /* 1. Fundo escuro global (necessário para o neon destacar) */
        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stMain"] {
          background-color: var(--fundo-app) !important;
        }
        [data-testid="stSidebar"],
        [data-testid="stSidebar"] > div:first-child {
          background-color: #060d17 !important;
          border-right: 1px solid rgba(var(--neon-rgb), 0.32) !important;
        }
        /* 2. Títulos e valores de métricas — brilho neon forte */
        .stApp h1,
        .stApp h2,
        .stApp h3,
        .stApp h4,
        .stApp h5,
        .stApp h6,
        .stApp [data-testid="stHeadingWithActionElements"] *,
        .stApp [data-testid="stMetricValue"] * {
          color: var(--neon-texto) !important;
          text-shadow:
            0 0 6px var(--neon-forte),
            0 0 14px var(--neon-medio),
            0 0 26px var(--neon-suave) !important;
          font-weight: 800 !important;
          letter-spacing: 0.03em;
        }
        /* 3. Qualquer outro texto do sistema — neon nítido */
        .stApp p,
        .stApp label,
        .stApp li,
        .stApp a,
        .stApp small,
        .stApp strong,
        .stApp em,
        .stApp dt,
        .stApp dd,
        .stApp th,
        .stApp td,
        .stApp caption,
        .stApp legend,
        .stApp blockquote,
        .stApp span:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded):not(.material-icons),
        .stApp [data-testid="stMarkdownContainer"] *:not(code):not(pre):not([data-testid="stIconMaterial"]),
        .stApp [data-testid="stWidgetLabel"] *,
        .stApp [data-testid="stCaptionContainer"] *,
        .stApp [data-testid="stMetricLabel"] *,
        .stApp [data-testid="stMetricDelta"] *,
        .stApp [data-testid="stAlert"] p,
        .stApp [data-testid="stExpander"] summary p {
          color: var(--neon-texto) !important;
          text-shadow:
            0 0 4px var(--neon-medio),
            0 0 10px var(--neon-suave) !important;
        }
        /* 4. Ícones nativos do Streamlit sem borrão */
        [data-testid="stIconMaterial"],
        .material-symbols-rounded,
        .material-icons {
          color: var(--neon) !important;
          text-shadow: none !important;
        }
        /* 5. Códigos inline (ex.: setor e perfil na barra lateral) */
        .stApp code,
        .stApp pre {
          background-color: rgba(var(--neon-rgb), 0.10) !important;
          color: var(--neon-texto) !important;
          text-shadow: 0 0 5px var(--neon-medio) !important;
          border: 1px solid rgba(var(--neon-rgb), 0.30) !important;
          border-radius: 5px !important;
        }
        /* 6. Campos de digitação e selectboxes */
        .stTextInput input,
        .stTextArea textarea,
        .stNumberInput input,
        .stSelectbox div[data-baseweb="select"] > div,
        .stMultiSelect div[data-baseweb="select"] > div {
          background-color: rgba(10, 20, 34, 0.90) !important;
          color: var(--neon-texto) !important;
          text-shadow: 0 0 5px var(--neon-medio) !important;
          border: 1px solid rgba(var(--neon-rgb), 0.45) !important;
          caret-color: var(--neon) !important;
        }
        .stTextInput input::placeholder,
        .stTextArea textarea::placeholder {
          color: rgba(var(--neon-rgb), 0.45) !important;
          text-shadow: none !important;
        }
        .stTextInput input:focus,
        .stTextArea textarea:focus,
        .stNumberInput input:focus {
          border-color: var(--neon) !important;
          box-shadow: 0 0 12px var(--neon-medio) !important;
        }
        /* 7. Listas suspensas dos selectboxes (portal fora do .stApp) */
        [data-baseweb="popover"],
        [data-baseweb="menu"],
        [role="listbox"] {
          background-color: #0c1726 !important;
          border: 1px solid rgba(var(--neon-rgb), 0.45) !important;
        }
        [role="option"],
        [role="option"] * {
          color: var(--neon-texto) !important;
          text-shadow: 0 0 4px var(--neon-suave) !important;
        }
        [role="option"]:hover,
        [role="option"][aria-selected="true"] {
          background-color: rgba(var(--neon-rgb), 0.18) !important;
        }
        /* 8. Botões neon (incluindo "Entrar") */
        .stApp div.stButton > button,
        .stApp button[kind="primaryFormSubmit"],
        .stApp button[kind="secondaryFormSubmit"],
        .stApp [data-testid="stDownloadButton"] > button {
          background-color: rgba(var(--neon-rgb), 0.08) !important;
          border: 1.5px solid var(--neon) !important;
          border-radius: 8px !important;
          color: var(--neon-texto) !important;
          font-weight: 800 !important;
          letter-spacing: 0.06em !important;
          box-shadow:
            0 0 10px var(--neon-suave),
            inset 0 0 10px rgba(var(--neon-rgb), 0.10) !important;
          transition: all 0.22s ease !important;
        }
        .stApp div.stButton > button *,
        .stApp button[kind="primaryFormSubmit"] *,
        .stApp button[kind="secondaryFormSubmit"] *,
        .stApp [data-testid="stDownloadButton"] > button * {
          color: var(--neon-texto) !important;
          text-shadow: 0 0 6px var(--neon-medio) !important;
        }
        .stApp div.stButton > button:hover,
        .stApp button[kind="primaryFormSubmit"]:hover,
        .stApp button[kind="secondaryFormSubmit"]:hover,
        .stApp [data-testid="stDownloadButton"] > button:hover {
          background-color: var(--neon) !important;
          box-shadow:
            0 0 16px var(--neon-forte),
            0 0 30px var(--neon-medio) !important;
        }
        .stApp div.stButton > button:hover,
        .stApp div.stButton > button:hover *,
        .stApp button[kind="primaryFormSubmit"]:hover,
        .stApp button[kind="primaryFormSubmit"]:hover *,
        .stApp button[kind="secondaryFormSubmit"]:hover,
        .stApp button[kind="secondaryFormSubmit"]:hover *,
        .stApp [data-testid="stDownloadButton"] > button:hover,
        .stApp [data-testid="stDownloadButton"] > button:hover * {
          color: #061018 !important;
          text-shadow: none !important;
        }
        /* 9. Abas, linhas divisórias, expanders e alertas */
        hr {
          border: none !important;
          border-top: 1px solid rgba(var(--neon-rgb), 0.45) !important;
          box-shadow: 0 0 8px var(--neon-suave) !important;
        }
        .stTabs [data-baseweb="tab"] {
          background-color: rgba(15, 27, 45, 0.72) !important;
          border: 1px solid rgba(var(--neon-rgb), 0.22) !important;
          border-radius: 8px 8px 0 0 !important;
        }
        .stTabs [aria-selected="true"] {
          border-bottom: 3px solid var(--neon) !important;
          box-shadow: 0 4px 12px var(--neon-suave) !important;
        }
        [data-testid="stExpander"] {
          background-color: rgba(15, 27, 45, 0.78) !important;
          border: 1px solid rgba(var(--neon-rgb), 0.35) !important;
          border-radius: 10px !important;
        }
        [data-testid="stAlert"] {
          background-color: rgba(13, 26, 43, 0.88) !important;
          border: 1px solid rgba(var(--neon-rgb), 0.40) !important;
          box-shadow: 0 0 12px var(--neon-suave) !important;
        }
        </style>
    """).strip()
    st.markdown(css, unsafe_allow_html=True)


def ocultar_chrome_streamlit(ocultar_header_completo: bool = False):
    regra_header = (
        'header[data-testid="stHeader"] { display: none !important; }'
        if ocultar_header_completo
        else 'header[data-testid="stHeader"] { background: transparent !important; }'
    )
    st.markdown(
        f"""
<style>
{regra_header}
#MainMenu,
footer,
[data-testid="stToolbar"],
[data-testid="stToolbarActions"],
[data-testid="stAppDeployButton"],
[data-testid="stMainMenu"],
[data-testid="stDecoration"],
[data-testid="stStatusWidget"],
.viewerBadge_container,
[class^="viewerBadge"],
[class*="viewerBadge"] {{
  display: none !important;
  visibility: hidden !important;
}}
</style>
        """.strip(),
        unsafe_allow_html=True,
    )


def aplicar_fundo_login(caminho_img: str = "LOGO-VIGIA-NAVAL.png"):
    bg_img_css = ""
    if os.path.exists(caminho_img):
        with open(caminho_img, "rb") as img:
            b64 = base64.b64encode(img.read()).decode()
        bg_img_css = (
            f'background-image: linear-gradient(rgba(8, 17, 28, 0.18), rgba(8, 17, 28, 0.28)), '
            f'url("data:image/png;base64,{b64}") !important;'
        )

    st.markdown(
        f"""
<style>
[data-testid="stSidebar"] {{
  display: none !important;
}}
.stApp {{
  background-color: #08111c !important;
  {bg_img_css}
  background-size: contain !important;
  background-position: center center !important;
  background-repeat: no-repeat !important;
  background-attachment: fixed !important;
}}
[data-testid="stAppViewContainer"],
[data-testid="stMain"] {{
  background: transparent !important;
}}
.block-container {{
  padding-top: 10vh !important;
  padding-bottom: 1rem !important;
  max-width: 100% !important;
}}
[data-testid="stForm"] {{
  background: rgba(9, 17, 28, 0.80) !important;
  backdrop-filter: blur(8px) !important;
  -webkit-backdrop-filter: blur(8px) !important;
  border: 1.5px solid rgba(var(--neon-rgb), 0.45) !important;
  border-radius: 14px !important;
  padding: 1.5rem 1.8rem !important;
  box-shadow: 0 0 20px var(--neon-suave), 0 12px 32px rgba(0, 0, 0, 0.55) !important;
}}
</style>
        """.strip(),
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

    valores = aba.get_all_values()
    if len(valores) < 2:
        return pd.DataFrame()

    cabecalhos = [str(c).strip().lower() for c in valores[0]]
    indices_validos = [i for i, c in enumerate(cabecalhos) if c != ""]
    colunas_validas = [cabecalhos[i] for i in indices_validos]

    linhas_ajustadas = [
        [r[i] if i < len(r) else "" for i in indices_validos]
        for r in valores[1:]
        if any(str(cel).strip() for cel in r)
    ]
    if not linhas_ajustadas:
        return pd.DataFrame(columns=colunas_validas)

    return pd.DataFrame(linhas_ajustadas, columns=colunas_validas)


def tela_login():
    ocultar_chrome_streamlit(ocultar_header_completo=True)
    aplicar_fundo_login("LOGO-VIGIA-NAVAL.png")

    _, col_l, _ = st.columns([1.15, 1.0, 1.15])
    with col_l:
        with st.form("form_login_vigia"):
            st.markdown(
                """
<div style="text-align: center; margin-bottom: 0.8rem;">
<h2 style="margin: 0;">🛡️ VIGIA NAVAL</h2>
<p style="margin: 0.25rem 0 0 0; font-size: 0.88rem;">Hospital Naval de Brasília — UG 787700</p>
</div>
                """.strip(),
                unsafe_allow_html=True,
            )
            nip_in = st.text_input("NIP:")
            senha_in = st.text_input("Senha:", type="password")
            entrar = st.form_submit_button("Entrar", type="primary", width="stretch")

        if entrar:
            nip_alvo = limpar_nip(nip_in)
            senha_alvo = senha_in.strip()
            if not nip_alvo or not senha_alvo:
                st.error("Informe NIP e senha.")
                return

            try:
                df_u = carregar_usuarios_sheets()
                if df_u.empty:
                    st.error("A aba 'usuarios' está vazia.")
                    return

                colunas_obrigatorias = {"nip", "senha"}
                faltando = colunas_obrigatorias - set(df_u.columns)
                if faltando:
                    st.error(
                        f"Colunas ausentes na aba 'usuarios': {', '.join(sorted(faltando))}. "
                        f"Encontradas: {', '.join(df_u.columns)}"
                    )
                    return

                df_u["_nip_norm"] = df_u["nip"].apply(limpar_nip)
                df_u["_senha_norm"] = df_u["senha"].astype(str).str.strip()

                match = df_u[
                    (df_u["_nip_norm"] == nip_alvo)
                    & (df_u["_senha_norm"] == senha_alvo)
                ]
                if match.empty:
                    st.error("NIP ou senha inválidos.")
                    return

                row = match.iloc[0]
                if "ativo" in df_u.columns and not para_bool(row.get("ativo", False)):
                    st.error("Usuário inativo. Procure o administrador do sistema.")
                    return

                perfil_norm = normalizar_chave(row.get("perfil", ""))
                st.session_state["usuario_logado"] = {
                    "nip": row["_nip_norm"],
                    "posto_grad": str(row.get("posto_grad", "")).strip(),
                    "nome": str(row.get("nome", "")).strip(),
                    "email": str(row.get("email", "")).strip(),
                    "setor": str(row.get("setor", "")).strip(),
                    "perfil_raw": str(row.get("perfil", "")).strip(),
                    "perfil_norm": perfil_norm,
                    "is_gestor": para_bool(row.get("is_gestor", "")),
                    "is_fiscal_tecnico": para_bool(row.get("is_fiscal_tecnico", "")),
                    "is_fiscal_administrativo": para_bool(row.get("is_fiscal_administrativo", "")),
                    "is_fiscal_setorial": para_bool(row.get("is_fiscal_setorial", "")),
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
aplicar_tema_neon()

if "usuario_logado" not in st.session_state:
    tela_login()
    st.stop()

ocultar_chrome_streamlit(ocultar_header_completo=False)
user = st.session_state["usuario_logado"]

funcoes_extras = []
if user["is_gestor"]:
    funcoes_extras.append("Gestor")
if user["is_fiscal_tecnico"]:
    funcoes_extras.append("Fiscal Técnico")
if user["is_fiscal_administrativo"]:
    funcoes_extras.append("Fiscal Administrativo")
if user["is_fiscal_setorial"]:
    funcoes_extras.append("Fiscal Setorial")

email_txt = f"  \nE-mail: `{user['email']}`" if user["email"] else ""
extras_txt = f"  \nFunções: `{', '.join(funcoes_extras)}`" if funcoes_extras else ""

with st.sidebar:
    st.success(
        f"**{user['posto_grad']} {user['nome']}**  \n"
        f"Setor: `{user['setor']}`  \n"
        f"Perfil: `{user['perfil_raw']}`"
        f"{email_txt}"
        f"{extras_txt}"
    )
    if user["perfil_norm"] == "ADMIN":
        chaves_mod = list(MODULOS_DISPONIVEIS.keys())
        idx_atual = (
            chaves_mod.index(st.session_state["modulo_ativo"])
            if st.session_state["modulo_ativo"] in chaves_mod
            else 0
        )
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
