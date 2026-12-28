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
    observacoes=None,
    frete_total=0
):
    from decimal import Decimal

    frete = Decimal(str(frete_total))

    if not frete.is_finite() or frete < 0:
        raise ValueError(
            "O frete deve ser um valor válido e não negativo."
        )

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
        "frete_total": float(frete),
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



def obter_recebimento(recebimento_id):
    cliente = conectar_supabase()

    resposta = (
        cliente.table("recebimentos")
        .select("*")
        .eq("id", recebimento_id)
        .single()
        .execute()
    )

    return resposta.data

def atualizar_item_recebimento(
    item_id,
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

    cliente.rpc(
        "atualizar_item_recebimento",
        {
            "p_item_id": int(item_id),
            "p_quantidade": str(quantidade),
            "p_preco_unitario": str(preco_unitario),
            "p_lote": lote,
            "p_validade": (
                str(validade) if validade else None
            ),
            "p_observacoes": observacoes
        }
    ).execute()
    
def confirmar_recebimento(recebimento_id):
    cliente = conectar_supabase()

    resposta = cliente.rpc(
        "confirmar_recebimento",
        {
            "p_recebimento_id": int(recebimento_id)
        }
    ).execute()

    return resposta.data

def excluir_item_recebimento(item_id):
    cliente = conectar_supabase()

    resposta = cliente.rpc(
        "excluir_item_recebimento",
        {
            "p_item_id": int(item_id)
        }
    ).execute()

    return resposta.data
