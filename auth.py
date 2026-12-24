import streamlit as st
from supabase import create_client


def conectar_supabase_auth():
    return create_client(
        st.secrets["SUPABASE_URL"],
        st.secrets["SUPABASE_KEY"]
    )


def autenticar(email, senha):
    cliente = conectar_supabase_auth()

    resposta = cliente.auth.sign_in_with_password({
        "email": email,
        "password": senha
    })

    if not resposta.user or not resposta.session:
        raise ValueError("Não foi possível autenticar o usuário.")

    return resposta.session
