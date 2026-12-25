
from database_supabase import conectar_supabase


def consultar_saldos_estoque():
    cliente = conectar_supabase()

    resposta = cliente.rpc(
        "consultar_saldos_estoque"
    ).execute()

    return resposta.data or []
