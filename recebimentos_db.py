from database_supabase import conectar_supabase


def listar_recebimentos():
    cliente = conectar_supabase()

    resposta = (
        cliente.table("recebimentos")
        .select(
            "id, fornecedor_id, data_recebimento, "
            "numero_documento, observacoes, "
            "status, criado_em, confirmado_em"
        )
        .order("id", desc=True)
        .execute()
    )

    return resposta.data or []


def listar_itens_recebimento(recebimento_id):
    cliente = conectar_supabase()

    resposta = (
        cliente.table("recebimento_itens")
        .select("*")
        .eq("recebimento_id", recebimento_id)
        .order("id")
        .execute()
    )

    return resposta.data or []


def criar_recebimento(
    fornecedor_id,
    data_recebimento,
    numero_documento=None,
    observacoes=None
):
    cliente = conectar_supabase()

    dados = {
        "fornecedor_id": fornecedor_id,
        "data_recebimento": str(data_recebimento),
        "numero_documento": (
            numero_documento.strip()
            if numero_documento else None
        ),
        "observacoes": (
            observacoes.strip()
            if observacoes else None
        ),
        "status": "rascunho"
    }

    resposta = (
        cliente.table("recebimentos")
        .insert(dados)
        .execute()
    )

    return resposta.data[0]


def adicionar_item_recebimento(
    recebimento_id,
    material_codigo,
    quantidade,
    preco_unitario,
    lote=None,
    validade=None,
    observacoes=None
):
    if quantidade <= 0:
        raise ValueError(
            "A quantidade deve ser maior que zero."
        )

    if preco_unitario < 0:
        raise ValueError(
            "O preço unitário não pode ser negativo."
        )

    cliente = conectar_supabase()

    dados = {
        "recebimento_id": recebimento_id,
        "material_codigo": material_codigo,
        "quantidade": quantidade,
        "preco_unitario": preco_unitario,
        "lote": lote.strip() if lote else None,
        "validade": str(validade) if validade else None,
        "observacoes": (
            observacoes.strip()
            if observacoes else None
        )
    }

    resposta = (
        cliente.table("recebimento_itens")
        .insert(dados)
        .execute()
    )

    return resposta.data[0]
