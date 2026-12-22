from database import GROUPS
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
        .select("codigo, grupo, descricao, unidade, centro_custo, ativo")
        .execute()
    )

    itens = resposta.data

    for item in itens:
        item["categoria"] = GROUPS[item["grupo"]][0]

    return sorted(itens, key=lambda x: (x["grupo"], int(x["codigo"])))


def cadastrar_material_teste(grupo, descricao, unidade, centro_custo=""):
    if grupo not in GROUPS:
        raise ValueError("Grupo inválido.")

    descricao = descricao.strip()
    unidade = unidade.strip()

    if not descricao or not unidade:
        raise ValueError("Descrição e unidade são obrigatórias.")

    cliente = conectar_supabase()

    inicio = GROUPS[grupo][1]

    resposta = (
        cliente.table("materiais")
        .select("codigo")
        .eq("grupo", grupo)
        .execute()
    )

    codigos = [
        int(item["codigo"])
        for item in resposta.data
        if item["codigo"].isdigit()
    ]

    proximo = max([inicio - 1] + codigos) + 1

    cliente.table("materiais").insert({
        "codigo": str(proximo),
        "grupo": grupo,
        "descricao": descricao,
        "unidade": unidade,
        "centro_custo": centro_custo.strip(),
        "ativo": True
    }).execute()

    return str(proximo)


def atualizar_material(codigo, descricao, unidade, centro_custo, ativo):
    descricao = descricao.strip()
    unidade = unidade.strip()
    centro_custo = (centro_custo or "").strip()

    if not descricao or not unidade:
        raise ValueError("Descrição e unidade são obrigatórias.")

    cliente = conectar_supabase()

    resposta = (
        cliente.table("materiais")
        .update({
            "descricao": descricao,
            "unidade": unidade,
            "centro_custo": centro_custo,
            "ativo": bool(ativo)
        })
        .eq("codigo", str(codigo))
        .select("codigo")
        .execute()
    )

    if not resposta.data:
        raise ValueError("Material não encontrado ou alteração não autorizada.")

