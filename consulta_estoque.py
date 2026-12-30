"""El Patrón — consulta de estoque e valorização, exclusivamente para leitura."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import unicodedata

import streamlit as st
from database_supabase import conectar_supabase

GRUPOS = {
    "010": "ME",
    "020": "MP",
    "030": "PA",
    "140": "OPEX",
    "180": "PI",
}
CAMPOS_MATERIAL = "codigo,descricao,unidade,grupo,ativo,controla_estoque"
ZERO = Decimal("0")


def decimal_validado(valor):
    """Não converte nulos, NaN ou valores inválidos para zero."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        d = Decimal(str(valor))
        return d if d.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def formatar_numero(valor, casas=None):
    if valor is None:
        return "—"
    if casas is None:
        texto = format(valor, ",f")
        if "." in texto:
            texto = texto.rstrip("0").rstrip(".")
    else:
        with localcontext() as ctx:
            ctx.prec = max(50, len(valor.as_tuple().digits) + casas + 4)
