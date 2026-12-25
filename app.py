import streamlit as st
from auth import autenticar
from database_supabase import conectar_supabase

st.set_page_config(
    page_title="El Patrón | Gestão",
    page_icon="📦",
    layout="wide"
)

if "sessao_supabase" not in st.session_state:
    st.session_state["sessao_supabase"] = None

if st.session_state["sessao_supabase"] is None:
    st.title("🔐 El Patrón — Acesso ao sistema")

    with st.form("login"):
        email = st.text_input("E-mail")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button(
            "Entrar",
            type="primary"
        )

    if entrar:
        try:
            sessao = autenticar(email, senha)
            st.session_state["sessao_supabase"] = sessao
            st.rerun()
        except Exception as erro:
            st.error(
                "Falha na autenticação. Consulte os logs."
            )
            print(
                f"Erro de autenticação: "
                f"{type(erro).__name__}: {erro}",
                flush=True
            )

    st.stop()

try:
    
if st.sidebar.button("🧪 Criar ficha técnica de teste"):
    try:
        cliente = conectar_supabase()

        resposta = (
            cliente.table("fichas_tecnicas")
            .insert({
                "produto_codigo": "180000",
                "quantidade_base": 1,
                "descricao": "Teste - Frango Cozido e Desfiado"
            })
            .execute()
        )

        if resposta.data:
            st.sidebar.success(
                f"Ficha criada! ID: {resposta.data[0]['id']}"
            )
        else:
            st.sidebar.warning("Cadastro sem retorno de dados.")

    except Exception as erro:
        st.sidebar.error(f"Erro ao cadastrar ficha: {erro}")


paginas = [
    st.Page(
        "cadastro_materiais.py",
        title="Materiais e produtos",
        icon="📦",
        default=True
    ),
    st.Page(
        "pages/1_Fornecedores.py",
        title="Fornecedores",
        icon="🏢"
    ),
    st.Page(
        "recebimento_materiais.py",
        title="Recebimento de materiais",
        icon="📥"
    ),
    st.Page(
        "consulta_estoque.py",
        title="Consulta de Estoque",
        icon="📊"
    )
]
navegacao = st.navigation(
    paginas,
    position="sidebar"
)
navegacao.run()
