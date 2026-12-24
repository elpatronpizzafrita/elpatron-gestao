import streamlit as st
from supabase import create_client

def conectar_supabase():
    cliente = create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"]
    )

    sessao = st.session_state.get("sessao_supabase")

    if sessao is None:
        raise PermissionError("Usuário não autenticado.")

    try:
        resposta = cliente.auth.refresh_session(
            sessao.refresh_token
        )

        if not resposta.session:
            raise PermissionError(
                "Não foi possível renovar a sessão."
            )

        nova_sessao = resposta.session

        st.session_state["sessao_supabase"] = nova_sessao

        cliente.postgrest.auth(
            nova_sessao.access_token
        )

        return cliente

    except Exception as erro:
        st.session_state["sessao_supabase"] = None

        raise PermissionError(
            "Sessão expirada ou inválida. "
            "Faça login novamente."
        ) from erro


def autenticar(email, senha):
    cliente = conectar_supabase()
    resposta = cliente.auth.sign_in_with_password({
        "email": email,
        "password": senha
    })

    if not resposta.user or not resposta.session:
        raise ValueError("Não foi possível autenticar o usuário.")

    return resposta.session
