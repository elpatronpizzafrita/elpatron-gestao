from database_supabase import conectar_supabase


def listar_fornecedores(apenas_ativos=False):
    cliente = conectar_supabase()

    consulta = (
        cliente.table("fornecedores")
        .select("id, nome, documento, ativo")
        .order("nome")
    )

    if apenas_ativos:
        consulta = consulta.eq("ativo", True)

    resposta = consulta.execute()
    return resposta.data or []


def cadastrar_fornecedor(nome, documento=None):
    nome = nome.strip()
    documento = (documento or "").strip()

    if not nome:
        raise ValueError("Informe o nome do fornecedor.")

    documento = "".join(
        caractere for caractere in documento
        if caractere.isdigit()
    ) or None

    if documento and len(documento) not in (11, 14):
        raise ValueError("CPF/CNPJ deve ter 11 ou 14 dígitos.")

    cliente = conectar_supabase()

    resposta = (
        cliente.table("fornecedores")
        .insert({
            "nome": nome,
            "documento": documento,
            "ativo": True
        })
        .execute()
    )

    return resposta.data[0]


def atualizar_fornecedor(
    fornecedor_id, nome, documento, ativo
):
    nome = nome.strip()
    documento = "".join(
        c for c in (documento or "")
        if c.isdigit()
    ) or None

    if not nome:
        raise ValueError("Informe o nome do fornecedor.")

    if documento and len(documento) not in (11, 14):
        raise ValueError("CPF/CNPJ deve ter 11 ou 14 dígitos.")

    cliente = conectar_supabase()

    resposta = (
        cliente.table("fornecedores")
        .update({
            "nome": nome,
            "documento": documento,
            "ativo": bool(ativo)
        })
        .eq("id", fornecedor_id)
        .execute()
    )

    return resposta.data
