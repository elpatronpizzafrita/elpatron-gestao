
import streamlit as st

from fornecedores_db import (
    listar_fornecedores,
    cadastrar_fornecedor,
    atualizar_fornecedor,
)

st.title("Fornecedores")

if st.session_state.get("sessao_supabase") is None:
    st.warning("Faça login para acessar esta página.")
    st.stop()

aba_novo, aba_consulta = st.tabs([
    "Novo fornecedor",
    "Consultar / Editar"
])

with aba_novo:
    with st.form("form_fornecedor"):
        nome = st.text_input("Nome do fornecedor")
        documento = st.text_input(
            "CPF/CNPJ (opcional)"
        )
        salvar = st.form_submit_button(
            "Cadastrar fornecedor"
        )

    if salvar:
        try:
            fornecedor = cadastrar_fornecedor(
                nome, documento
            )
            st.success(
                f"Fornecedor cadastrado! "
                f"Código: {fornecedor['id']}"
            )
        except Exception as erro:
            st.error(str(erro))

with aba_consulta:
    fornecedores = listar_fornecedores()

    if not fornecedores:
        st.info("Nenhum fornecedor cadastrado.")
    else:
        for fornecedor in fornecedores:
            with st.expander(
                f"{fornecedor['id']} - "
                f"{fornecedor['nome']}"
            ):
                with st.form(
                    f"editar_{fornecedor['id']}"
                ):
                    nome_edit = st.text_input(
                        "Nome",
                        value=fornecedor["nome"]
                    )
                    doc_edit = st.text_input(
                        "CPF/CNPJ",
                        value=fornecedor["documento"] or ""
                    )
                    ativo_edit = st.checkbox(
                        "Ativo",
                        value=fornecedor["ativo"]
                    )
                    atualizar = st.form_submit_button(
                        "Salvar alterações"
                    )

                if atualizar:
                    try:
                        atualizar_fornecedor(
                            fornecedor["id"],
                            nome_edit,
                            doc_edit,
                            ativo_edit
                        )
                        st.success("Fornecedor atualizado.")
                        st.rerun()
                    except Exception as erro:
                        st.error(str(erro))
