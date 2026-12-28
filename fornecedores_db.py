from database_supabase import conectar_supabase


CAMPOS_FORNECEDOR = [
    "nome_fantasia",
    "nome_contato",
    "telefone",
    "email",
    "endereco",
    "cidade",
    "uf",
    "observacoes",
]


def limpar_documento(documento):
    numeros = "".join(
        caractere for caractere in (documento or "")
        if caractere.isdigit()
    )

    if numeros and len(numeros) not in (11, 14):
        raise ValueError(
            "CPF/CNPJ deve conter 11 ou 14 dígitos."
        )

    return numeros or None


def preparar_dados(nome, documento=None, **campos):
    nome = (nome or "").strip()

    if not nome:
        raise ValueError("Informe o nome do fornecedor.")

    dados = {
        "nome": nome,
        "documento": limpar_documento(documento),
    }

    for campo in CAMPOS_FORNECEDOR:
        valor = (campos.get(campo) or "").strip()

        if campo == "uf" and valor:
            valor = valor.upper()
            if len(valor) != 2:
                raise ValueError(
                    "UF deve conter duas letras."
                )

        dados[campo] = valor or None

    return dados


def listar_fornecedores(apenas_ativos=False):
    cliente = conectar_supabase()

    try:
        consulta = (
            cliente.table("fornecedores")
            .select("*")
            .order("nome")
        )

        if apenas_ativos:
            consulta = consulta.eq("ativo", True)

        resposta = consulta.execute()
        return resposta.data or []

    except Exception as erro:
        print(f"ERRO AO CONSULTAR FORNECEDORES: {repr(erro)}")
        raise


def cadastrar_fornecedor(nome, documento=None, **campos):
    dados = preparar_dados(
        nome, documento, **campos
    )
    dados["ativo"] = True

    cliente = conectar_supabase()

    resposta = (
        cliente.table("fornecedores")
        .insert(dados)
        .execute()
    )

    return resposta.data[0]


def atualizar_fornecedor(
    fornecedor_id, nome, documento, ativo, **campos
):
    dados = preparar_dados(
        nome, documento, **campos
    )
    dados["ativo"] = bool(ativo)

    cliente = conectar_supabase()

    resposta = (
        cliente.table("fornecedores")
        .update(dados)
        .eq("id", fornecedor_id)
        .execute()
    )

    return resposta.data
