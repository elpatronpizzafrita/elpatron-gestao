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

    cliente.postgrest.auth(sessao.access_token)
    return cliente
