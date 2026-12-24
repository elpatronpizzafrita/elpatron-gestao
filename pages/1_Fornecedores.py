import streamlit as st

from fornecedores_db import (
    listar_fornecedores,
    cadastrar_fornecedor,
    atualizar_fornecedor,
)

st.title("🏢 Fornecedores")

if st.session_state.get("sessao_supabase") is None:
    st.warning("Faça login para acessar esta página.")
    st.stop()


def campos_fornecedor(prefixo, dados=None):
    dados = dados or {}

    nome = st.text_input(
        "Nome / Razão social *",
        value=dados.get("nome") or "",
        key=f"{prefixo}_nome"
    )

    nome_fantasia = st.text_input(
        "Nome fantasia",
        value=dados.get("nome_fantasia") or "",
        key=f"{prefixo}_fantasia"
    )

    documento = st.text_input(
        "CPF/CNPJ",
        value=dados.get("documento") or "",
        key=f"{prefixo}_documento"
    )

    nome_contato = st.text_input(
        "Nome do contato",
        value=dados.get("nome_contato") or "",
        key=f"{prefixo}_contato"
    )

    telefone = st.text_input(
        "Telefone / WhatsApp",
        value=dados.get("telefone") or "",
        key=f"{prefixo}_telefone"
    )

    email = st.text_input(
        "E-mail",
        value=dados.get("email") or "",
        key=f"{prefixo}_email"
    )

    endereco = st.text_input(
        "Endereço",
        value=dados.get("endereco") or "",
        key=f"{prefixo}_endereco"
    )

    cidade = st.text_input(
        "Cidade",
        value=dados.get("cidade") or "",
        key=f"{prefixo}_cidade"
    )

    uf = st.text_input(
        "UF",
        value=dados.get("uf") or "",
        max_chars=2,
        key=f"{prefixo}_uf"
    )

    observacoes = st.text_area(
        "Observações",
        value=dados.get("observacoes") or "",
        key=f"{prefixo}_observacoes"
    )

    return {
        "nome": nome,
        "documento": documento,
        "nome_fantasia": nome_fantasia,
        "nome_contato": nome_contato,
        "telefone": telefone,
        "email": email,
        "endereco": endereco,
        "cidade": cidade,
        "uf": uf,
        "observacoes": observacoes,
    }


aba_novo, aba_consulta = st.tabs([
    "Novo fornecedor",
    "Consultar / Editar"
])

with aba_novo:
    st.caption("* Campo obrigatório")

    with st.form("form_fornecedor", clear_on_submit=True):
        dados_novos = campos_fornecedor("novo")

        salvar = st.form_submit_button(
            "Cadastrar fornecedor",
            type="primary"
        )

    if salvar:
        try:
            fornecedor = cadastrar_fornecedor(
                **dados_novos
            )

            st.success(
                f"Fornecedor cadastrado! "
                f"Código: {fornecedor['id']}"
            )

        except Exception as erro:
            st.error(f"Erro ao cadastrar: {erro}")


with aba_consulta:
    try:
        fornecedores = listar_fornecedores()

        if not fornecedores:
            st.info("Nenhum fornecedor cadastrado.")

        else:
            for fornecedor in fornecedores:
                situacao = (
                    "Ativo" if fornecedor["ativo"]
                    else "Inativo"
                )

                titulo = (
                    f"{fornecedor['id']} — "
                    f"{fornecedor['nome']} "
                    f"({situacao})"
                )

                with st.expander(titulo):
                    with st.form(
                        f"editar_{fornecedor['id']}"
                    ):
                        dados_edicao = campos_fornecedor(
                            f"editar_{fornecedor['id']}",
                            fornecedor
                        )

                        ativo = st.checkbox(
                            "Fornecedor ativo",
                            value=bool(fornecedor["ativo"]),
                            key=f"ativo_{fornecedor['id']}"
                        )

                        atualizar = st.form_submit_button(
                            "Salvar alterações",
                            type="primary"
                        )

                    if atualizar:
                        try:
                            atualizar_fornecedor(
                                fornecedor["id"],
                                ativo=ativo,
                                **dados_edicao
                            )

                            st.success(
                                "Fornecedor atualizado."
                            )
                            st.rerun()

                        except Exception as erro:
                            st.error(
                                f"Erro ao atualizar: {erro}"
                            )

    except Exception as erro:
        st.error(
            f"Erro ao consultar fornecedores: {erro}"
        )
