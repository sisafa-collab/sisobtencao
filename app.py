import base64
import html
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


def esc(valor) -> str:
    return html.escape(str(valor or ""), quote=True)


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
        /* 1. Fundo escuro global e ocultamento definitivo da barra lateral */
        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stMain"] {
          background-color: var(--fundo-app) !important;
        }
        [data-testid="stSidebar"],
        [data-testid="collapsedControl"],
        [data-testid="stSidebarCollapsedControl"] {
          display: none !important;
          visibility: hidden !important;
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
        /* 5. Códigos inline */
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
        .stTextInput input:disabled,
        .stTextArea textarea:disabled {
          opacity: 0.92 !important;
          -webkit-text-fill-color: rgba(var(--neon-rgb), 0.90) !important;
          color: rgba(var(--neon-rgb), 0.90) !important;
          background-color: rgba(8, 17, 28, 0.65) !important;
          border: 1px dashed rgba(var(--neon-rgb), 0.35) !important;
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
        /* 8. Botões neon */
        .stApp div.stButton > button,
        .stApp button[kind="primaryFormSubmit"],
        .stApp button[kind="secondaryFormSubmit"],
        .stApp [data-testid="stDownloadButton"] > button {
          background-color: rgba(var(--neon-rgb), 0.08) !important;
          border: 1.5px solid var(--neon) !important;
          border-radius: 8px !important;
          color: var(--neon-texto) !important;
          font-weight: 800 !important;
          letter-spacing: 0.04em !important;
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
        /* 9. Barra superior e painel Dados do usuário */
        .st-key-vigia_topbar {
          background: rgba(6, 13, 23, 0.94) !important;
          border: 1.5px solid rgba(var(--neon-rgb), 0.45) !important;
          border-radius: 12px !important;
          padding: 0.65rem 1.0rem !important;
          box-shadow: 0 0 16px var(--neon-suave) !important;
          margin-bottom: 0.75rem !important;
        }
        .st-key-vigia_topbar button {
          white-space: nowrap !important;
        }
        .vigia-topbar-info {
          display: flex;
          flex-direction: column;
          justify-content: center;
          line-height: 1.3;
        }
        .vigia-topbar-brand {
          font-size: 1.05rem;
          font-weight: 800;
          letter-spacing: 0.05em;
          color: var(--neon-texto);
          text-shadow: 0 0 6px var(--neon-forte), 0 0 14px var(--neon-medio);
        }
        .vigia-topbar-user {
          font-size: 0.88rem;
          margin-top: 0.15rem;
          color: var(--neon-texto);
        }
        .st-key-vigia_dados_usuario {
          background: rgba(9, 17, 28, 0.94) !important;
          border: 1.5px solid rgba(var(--neon-rgb), 0.45) !important;
          border-radius: 12px !important;
          padding: 1.0rem 1.25rem !important;
          box-shadow: 0 0 18px var(--neon-suave) !important;
          margin-bottom: 1.0rem !important;
        }
        /* 10. Abas, linhas divisórias, expanders e alertas */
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


def ocultar_chrome_streamlit(ajustar_topo_interno: bool = False):
    padding_css = (
        ".block-container { padding-top: 1.0rem !important; padding-bottom: 1.5rem !important; }"
        if ajustar_topo_interno
        else ""
    )
    st.markdown(
        f"""
<style>
header[data-testid="stHeader"] {{
  display: none !important;
}}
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
{padding_css}
</style>
        """.strip(),
        unsafe_allow_html=True,
    )


def aplicar_fundo_login():
    st.markdown(
        """
<style>
.stApp,
[data-testid="stAppViewContainer"],
[data-testid="stMain"] {
  background-color: #09111c !important;
  background-image: none !important;
}
.block-container {
  min-height: 100vh !important;
  display: flex !important;
  flex-direction: column !important;
  justify-content: center !important;
  max-width: 1420px !important;
  padding: 1.5rem 4vw !important;
  margin: 0 auto !important;
}
/* Logo inteira livre, fundida no fundo #09111c sem bordas nem filtro */
.vigia-login-logo {
  display: block;
  width: 100%;
  max-height: 82vh;
  object-fit: contain;
  margin: 0 auto;
  user-select: none;
  -webkit-user-drag: none;
}
/* Formulário clean: sem caixa verde, só uma divisória vertical neon sutil */
.stApp [data-testid="stForm"] {
  background: transparent !important;
  border-style: solid !important;
  border-width: 0 0 0 1px !important;
  border-image: linear-gradient(to bottom, transparent 0%, rgba(var(--neon-rgb), 0.50) 50%, transparent 100%) 1 !important;
  border-radius: 0 !important;
  box-shadow: none !important;
  backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important;
  padding: 2.2rem 0.5rem 2.2rem 2.6rem !important;
  max-width: 370px !important;
  margin: 0 auto !important;
}
/* Título minimalista acima dos campos */
.vigia-login-title {
  font-size: 1.05rem;
  font-weight: 800;
  letter-spacing: 0.30em;
  text-transform: uppercase;
  color: var(--neon-texto);
  text-shadow: 0 0 8px var(--neon-forte), 0 0 18px var(--neon-suave);
  margin: 0 0 0.55rem 0;
}
.vigia-login-accent {
  width: 44px;
  height: 2px;
  background: var(--neon);
  box-shadow: 0 0 10px var(--neon-forte);
  border-radius: 2px;
  margin-bottom: 1.8rem;
}
/* Rótulos discretos e limpos */
.stApp [data-testid="stForm"] [data-testid="stWidgetLabel"] p {
  font-size: 0.78rem !important;
  font-weight: 700 !important;
  letter-spacing: 0.14em !important;
  text-transform: uppercase !important;
  color: rgba(var(--neon-rgb), 0.85) !important;
  text-shadow: none !important;
}
/* Campos minimalistas com linha inferior neon (sem retângulo pesado) */
.stApp [data-testid="stForm"] [data-baseweb="input"] {
  background: rgba(var(--neon-rgb), 0.03) !important;
  border: none !important;
  border-bottom: 1.5px solid rgba(var(--neon-rgb), 0.45) !important;
  border-radius: 6px 6px 0 0 !important;
  box-shadow: none !important;
  transition: border-color 0.25s ease, box-shadow 0.25s ease, background 0.25s ease !important;
}
.stApp [data-testid="stForm"] [data-baseweb="input"]:focus-within {
  background: rgba(var(--neon-rgb), 0.06) !important;
  border-bottom-color: var(--neon) !important;
  box-shadow: 0 8px 16px -10px var(--neon-forte) !important;
}
.stApp [data-testid="stForm"] [data-baseweb="base-input"],
.stApp [data-testid="stForm"] [data-baseweb="input"] input,
.stApp [data-testid="stForm"] [data-baseweb="input"] button {
  background: transparent !important;
  border: none !important;
  box-shadow: none !important;
}
.stApp [data-testid="stForm"] [data-baseweb="input"] input:focus {
  border: none !important;
  box-shadow: none !important;
}
.stApp [data-testid="stForm"] [data-baseweb="input"] input:-webkit-autofill {
  -webkit-box-shadow: 0 0 0 1000px #0c1a28 inset !important;
  -webkit-text-fill-color: var(--neon-texto) !important;
}
/* Botão Entrar limpo e proporcional */
.stApp [data-testid="stForm"] button[kind="primaryFormSubmit"] {
  margin-top: 0.9rem !important;
  min-height: 2.85rem !important;
  letter-spacing: 0.18em !important;
  text-transform: uppercase !important;
  font-size: 0.88rem !important;
  border-radius: 8px !important;
}
/* Celular / telas estreitas: logo em cima e divisória horizontal */
@media (max-width: 768px) {
.block-container {
  padding: 1.5rem 1.2rem !important;
  justify-content: flex-start !important;
}
.vigia-login-logo {
  max-height: 42vh;
  margin-bottom: 0.5rem;
}
.stApp [data-testid="stForm"] {
  border-width: 1px 0 0 0 !important;
  border-image: linear-gradient(to right, transparent 0%, rgba(var(--neon-rgb), 0.50) 50%, transparent 100%) 1 !important;
  padding: 1.6rem 0.2rem 1rem 0.2rem !important;
  max-width: 100% !important;
}
}
</style>
        """.strip(),
        unsafe_allow_html=True,
    )


@st.cache_resource(ttl=3600, show_spinner=False)
def obter_cliente_gspread():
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
    return gspread.authorize(creds)


def obter_planilha_e_aba_usuarios():
    client = obter_cliente_gspread()
    sheet_id = str(st.secrets.get("SHEET_ID", SHEET_ID_PADRAO)).strip()
    sh = client.open_by_key(sheet_id)
    aba = sh.worksheet("usuarios")
    return sh, aba


@st.cache_data(ttl=300, show_spinner=False)
def carregar_usuarios_sheets() -> pd.DataFrame:
    _, aba = obter_planilha_e_aba_usuarios()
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


def atualizar_senha_usuario_sheets(nip: str, senha_atual: str, nova_senha: str) -> tuple[bool, str]:
    from gspread.utils import rowcol_to_a1

    nip_alvo = limpar_nip(nip)
    sh, aba = obter_planilha_e_aba_usuarios()
    valores = aba.get_all_values()
    if len(valores) < 2:
        return False, "A aba 'usuarios' está vazia."

    cabecalhos = [str(c).strip().lower() for c in valores[0]]
    if "nip" not in cabecalhos or "senha" not in cabecalhos:
        return False, "As colunas 'nip' e/ou 'senha' não foram encontradas na aba 'usuarios'."

    idx_nip = cabecalhos.index("nip")
    idx_senha = cabecalhos.index("senha")

    linhas_encontradas = [
        (num_linha, r)
        for num_linha, r in enumerate(valores[1:], start=2)
        if idx_nip < len(r) and limpar_nip(r[idx_nip]) == nip_alvo
    ]
    if not linhas_encontradas:
        return False, "Usuário não localizado na planilha."
    if len(linhas_encontradas) > 1:
        return False, "NIP duplicado na aba 'usuarios'. Procure o administrador."

    num_linha, linha = linhas_encontradas[0]
    senha_planilha = str(linha[idx_senha]).strip() if idx_senha < len(linha) else ""
    if senha_planilha != senha_atual:
        return False, "A senha atual informada está incorreta."

    celula = rowcol_to_a1(num_linha, idx_senha + 1)
    nome_aba = aba.title.replace("'", "''")
    sh.values_update(
        f"'{nome_aba}'!{celula}",
        params={"valueInputOption": "RAW"},
        body={"values": [[nova_senha]]},
    )
    carregar_usuarios_sheets.clear()
    return True, "Senha alterada com sucesso! Use a nova senha no próximo login."


def obter_funcoes_extras(user: dict) -> list[str]:
    funcoes = []
    if user.get("is_gestor"):
        funcoes.append("Gestor")
    if user.get("is_fiscal_tecnico"):
        funcoes.append("Fiscal Técnico")
    if user.get("is_fiscal_administrativo"):
        funcoes.append("Fiscal Administrativo")
    if user.get("is_fiscal_setorial"):
        funcoes.append("Fiscal Setorial")
    return funcoes


def render_barra_superior(user: dict):
    nome_completo = f"{user['posto_grad']} {user['nome']}".strip()
    info_html = (
        f'<div class="vigia-topbar-info">'
        f'<span class="vigia-topbar-brand">🛡️ VIGIA NAVAL</span>'
        f'<span class="vigia-topbar-user">'
        f'<strong>{esc(nome_completo)}</strong> &nbsp;·&nbsp; '
        f'Setor: <code>{esc(user["setor"])}</code> &nbsp;·&nbsp; '
        f'Perfil: <code>{esc(user["perfil_raw"])}</code>'
        f'</span>'
        f'</div>'
    )
    painel_aberto = st.session_state.get("mostrar_dados_usuario", False)
    rotulo_dados = "✖ Fechar dados" if painel_aberto else "👤 Dados do usuário"

    with st.container(border=True, key="vigia_topbar"):
        if user["perfil_norm"] == "ADMIN":
            col_info, col_mod, col_dados, col_sair = st.columns(
                [3.0, 1.8, 1.5, 0.9], vertical_alignment="center"
            )
            with col_mod:
                chaves_mod = list(MODULOS_DISPONIVEIS.keys())
                idx_atual = (
                    chaves_mod.index(st.session_state["modulo_ativo"])
                    if st.session_state.get("modulo_ativo") in chaves_mod
                    else 0
                )
                st.session_state["modulo_ativo"] = st.selectbox(
                    "Trocar módulo (ADMIN):",
                    chaves_mod,
                    index=idx_atual,
                    format_func=lambda k: MODULOS_DISPONIVEIS[k],
                    label_visibility="collapsed",
                    key="admin_sel_modulo",
                )
        else:
            col_info, col_dados, col_sair = st.columns(
                [3.8, 1.5, 0.9], vertical_alignment="center"
            )

        with col_info:
            st.markdown(info_html, unsafe_allow_html=True)

        with col_dados:
            if st.button(rotulo_dados, width="stretch", key="btn_dados_usuario"):
                st.session_state["mostrar_dados_usuario"] = not painel_aberto
                st.rerun()

        with col_sair:
            if st.button("🚪 Sair", width="stretch", key="btn_sair"):
                st.session_state.pop("usuario_logado", None)
                st.session_state.pop("modulo_ativo", None)
                st.session_state.pop("mostrar_dados_usuario", None)
                st.rerun()


def render_painel_dados_usuario(user: dict):
    funcoes_extras = obter_funcoes_extras(user)
    funcoes_txt = ", ".join(funcoes_extras) if funcoes_extras else "Nenhuma"

    with st.container(border=True, key="vigia_dados_usuario"):
        st.markdown("#### 👤 Dados do usuário")
        col_dados, col_senha = st.columns([1.35, 1.0], gap="large")

        with col_dados:
            st.caption("Seus dados cadastrais (alterações são realizadas pelo administrador):")
            c1, c2 = st.columns(2)
            with c1:
                st.text_input("NIP:", value=user["nip"], disabled=True, key="du_nip")
                st.text_input("Posto/Grad:", value=user["posto_grad"], disabled=True, key="du_pg")
                st.text_input("Setor:", value=user["setor"], disabled=True, key="du_setor")
                st.text_input("Funções extras:", value=funcoes_txt, disabled=True, key="du_func")
            with c2:
                st.text_input("Nome:", value=user["nome"], disabled=True, key="du_nome")
                st.text_input(
                    "E-mail:",
                    value=user["email"] or "Não informado",
                    disabled=True,
                    key="du_email",
                )
                st.text_input("Perfil:", value=user["perfil_raw"], disabled=True, key="du_perfil")

        with col_senha:
            st.caption("Alterar senha de acesso:")
            with st.form("form_trocar_senha", clear_on_submit=True):
                senha_atual = st.text_input("Senha atual:", type="password")
                nova_senha = st.text_input("Nova senha:", type="password")
                confirmar_senha = st.text_input("Confirmar nova senha:", type="password")
                salvar_senha = st.form_submit_button(
                    "🔒 Salvar nova senha", type="primary", width="stretch"
                )

            if salvar_senha:
                s_atual = senha_atual.strip()
                s_nova = nova_senha.strip()
                s_conf = confirmar_senha.strip()

                if not s_atual or not s_nova or not s_conf:
                    st.error("Preencha a senha atual, a nova senha e a confirmação.")
                elif s_nova != s_conf:
                    st.error("A nova senha e a confirmação não coincidem.")
                elif len(s_nova) < 4:
                    st.error("A nova senha deve ter pelo menos 4 caracteres.")
                elif s_nova == s_atual:
                    st.error("A nova senha deve ser diferente da senha atual.")
                else:
                    try:
                        ok, msg = atualizar_senha_usuario_sheets(user["nip"], s_atual, s_nova)
                        if ok:
                            st.success(msg)
                        else:
                            st.error(msg)
                    except Exception as exc:
                        st.error(f"Erro ao atualizar senha na planilha: {exc}")


def tela_login(caminho_img: str = "LOGO-VIGIA-NAVAL.png"):
    ocultar_chrome_streamlit(ajustar_topo_interno=False)
    aplicar_fundo_login()

    col_logo, col_form = st.columns([1.75, 1.0], gap="large", vertical_alignment="center")

    with col_logo:
        if os.path.exists(caminho_img):
            with open(caminho_img, "rb") as img:
                b64 = base64.b64encode(img.read()).decode()
            st.markdown(
                f'<img class="vigia-login-logo" src="data:image/png;base64,{b64}" alt="VIGIA NAVAL">',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<h1 style="text-align: center;">VIGIA NAVAL</h1>',
                unsafe_allow_html=True,
            )

    with col_form:
        with st.form("form_login_vigia"):
            st.markdown(
                '<div class="vigia-login-title">Acesso</div>'
                '<div class="vigia-login-accent"></div>',
                unsafe_allow_html=True,
            )
            nip_in = st.text_input("NIP", placeholder="Somente números")
            senha_in = st.text_input("Senha", type="password", placeholder="Digite sua senha")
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
                st.session_state["mostrar_dados_usuario"] = False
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

ocultar_chrome_streamlit(ajustar_topo_interno=True)
user = st.session_state["usuario_logado"]

render_barra_superior(user)

if st.session_state.get("mostrar_dados_usuario", False):
    render_painel_dados_usuario(user)

modulo_ativo = st.session_state.get("modulo_ativo", "")

if modulo_ativo == "LICITACOES E CONTRATOS":
    render_licitacoes(user)
elif modulo_ativo == "MATERIAL":
    render_material(user)
elif modulo_ativo == "SETOR DEMANDANTE":
    render_demandante(user)
else:
    st.info(f"O módulo **{user['perfil_raw']}** ainda não foi ativado nesta versão do VIGIA NAVAL.")
