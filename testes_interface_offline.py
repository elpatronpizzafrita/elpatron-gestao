"""Testes independentes de Streamlit, Supabase e do banco real."""
import importlib.util
from pathlib import Path
from decimal import Decimal
import sys
import types
import unittest

st = types.ModuleType("streamlit")
db = types.ModuleType("database_supabase")
db.conectar_supabase = lambda: None
sys.modules["streamlit"] = st
sys.modules["database_supabase"] = db
spec = importlib.util.spec_from_file_location(
    "consulta_estoque", Path(__file__).with_name("consulta_estoque.py")
)
ce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ce)


def material(codigo, grupo="020", descricao="Matéria-prima", ativo=True, controla=True):
    return dict(codigo=codigo, grupo=grupo, descricao=descricao, ativo=ativo,
                controla_estoque=controla, unidade="kg")


def estoque(codigo, saldo, custo, valor):
    return dict(material_codigo=codigo, saldo=saldo, custo_medio=custo, valor_estoque=valor)


class TestesConsulta(unittest.TestCase):
    def test_pi_e_mp_com_mesma_fonte(self):
        linhas = ce.montar_linhas(
            [material("180000", "180", "Frango Cozido e Desfiado"), material("20010")],
            [estoque("180000", "6.2", "34.123456", "211.5654272"),
             estoque("20010", "1.5", "20", "30")]
        )
        self.assertEqual(ce.resumo(linhas)["total"], Decimal("241.5654272"))
        self.assertEqual(ce.resumo(linhas)["com_saldo"], 2)
        self.assertFalse(ce.resumo(linhas)["incompleto"])
