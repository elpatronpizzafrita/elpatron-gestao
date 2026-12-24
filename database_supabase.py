from config import GROUPS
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

def listar_materiais_teste():
    cliente = conectar_supabase()

    resposta = (
        cliente.table("materiais")
        .select("*")
        .order("codigo")
        .execute()
    )

    itens = resposta.data or []

    for item in itens:
        item["categoria"] = GROUPS[item["grupo"]][0]

    return sorted(
        itens,
        key=lambda x: (x["grupo"], int(x["codigo"]))
    )


def cadastrar_material_teste(
    grupo,
    descricao,
    unidade,
    centro_custo="",
    categoria_gasto=None,
    controla_estoque=None
):
    if grupo not in GROUPS:
        raise ValueError("Grupo inválido.")

    descricao = descricao.strip()
    unidade = unidade.strip()
    centro_custo = (centro_custo or "").strip()

    if not descricao or not unidade:
        raise ValueError("Descrição e unidade são obrigatórias.")

    cliente = conectar_supabase()

    resposta = cliente.rpc(
        "cadastrar_material",
        {
            "p_grupo": grupo,
            "p_descricao": descricao,
            "p_unidade": unidade,
            "p_centro_custo": centro_custo,
            "p_categoria_gasto": categoria_gasto,
            "p_controla_estoque": controla_estoque
        }
    ).execute()

    if resposta.data is None:
        raise RuntimeError(
            "O cadastro não retornou um código."
        )

    return str(resposta.data)


def atualizar_material(
    codigo,
    descricao,
    unidade,
    centro_custo,
    ativo,
    controla_estoque
):
    descricao = descricao.strip()
    unidade = unidade.strip()
    centro_custo = (centro_custo or "").strip()

    if not descricao or not unidade:
        raise ValueError(
            "Descrição e unidade são obrigatórias."
        )

    cliente = conectar_supabase()

    resposta = (
        cliente.table("materiais")
        .update({
            "descricao": descricao,
            "unidade": unidade,
            "centro_custo": centro_custo,
            "ativo": bool(ativo),
            "controla_estoque": bool(controla_estoque)
        })
        .eq("codigo", str(codigo))
        .select("codigo")
        .execute()
    )

    if not resposta.data:
        raise ValueError(
            "Material não encontrado ou alteração não autorizada."
        )

def listar_centros_custo():
    cliente = conectar_supabase()

    resposta = (
        cliente.table("centros_custo")
        .select("id, codigo, descricao, ativo")
        .order("codigo")
        .execute()
    )

    return resposta.data or []

def cadastrar_centro_custo(descricao):
    descricao = descricao.strip()

    if not descricao:
        raise ValueError("Informe a descrição do centro de custo.")

    cliente = conectar_supabase()

    resposta = cliente.rpc(
        "cadastrar_centro_custo",
        {"p_descricao": descricao}
    ).execute()

    if not resposta.data:
        raise RuntimeError("O cadastro não retornou um código.")

    return str(resposta.data)


def atualizar_centro_custo(codigo, descricao, ativo):
    descricao = descricao.strip()

    if not descricao:
        raise ValueError("A descrição é obrigatória.")

    cliente = conectar_supabase()

    resposta = (
        cliente.table("centros_custo")
        .update({
            "descricao": descricao,
            "ativo": bool(ativo)
        })
        .eq("codigo", str(codigo))
        .select("codigo")
        .execute()
    )

    if not resposta.data:
        raise ValueError(
            "Centro de custo não encontrado ou alteração não autorizada."
        )


        
def listar_categorias_gasto():
    cliente = conectar_supabase()

    resposta = (
        cliente.table("categorias_gasto")
        .select("id, nome, ativo")
        .eq("ativo", True)
        .order("nome")
        .execute()
    )    
    return resposta.data or []

