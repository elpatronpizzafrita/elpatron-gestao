"""Testes locais da montagem do payload. Não acessa o Supabase."""
import copy
from datetime import date
from decimal import Decimal
import json
import unittest

from vendas import decimal_br, id_rpc, montar_payload, rascunho_correcao, validar_item

DIA = date(2026, 12, 31)
CAB = dict(origem="instadelivery", numero_pedido=" 12345 ", data_venda=DIA,
           hora_venda="19:30", canal="delivery", situacao_pagamento="pago",
           taxa_entrega="7,00", desconto="2,00", acrescimo="1,00", valor_total="208,80")
ITENS = [
    {"descricao": "Pizza fictícia", "tipo": "personalizado", "quantidade": 1, "valor_total_item": "36,90",
     "material_codigo": None, "componentes": [{"descricao":"Sabor", "tipo":"sabor", "quantidade_por_unidade":"1"}]},
    {"descricao": "Meio a meio", "tipo": "meio_a_meio", "quantidade": 2, "valor_total_item": "120,00",
     "componentes": [{"descricao":"A","tipo":"metade","quantidade_por_unidade":"0,5"},
                     {"descricao":"B","tipo":"metade","quantidade_por_unidade":"0,5"}]},
    {"descricao": "Combo", "tipo": "combo", "quantidade": 1, "valor_total_item": "45,90",
     "componentes":[{"descricao":"Pizza","tipo":"item_combo","quantidade_por_unidade":"1"},
                    {"descricao":"Bebida","tipo":"item_combo","quantidade_por_unidade":"1"}]},
]

class TestVendas(unittest.TestCase):
    def setUp(self):
        self.cab = copy.deepcopy(CAB)
        self.itens = copy.deepcopy(ITENS)

    def payload(self):
        return montar_payload(self.cab, self.itens, hoje_ref=DIA)

    def test01_payload_compatibilidade(self):
        p = self.payload()
        self.assertEqual(set(p), {"p_origem","p_numero_pedido","p_data_venda","p_hora_venda","p_canal","p_situacao_pagamento","p_taxa_entrega","p_desconto","p_acrescimo","p_valor_total","p_itens","p_substitui_venda_id"})
        self.assertEqual(p["p_numero_pedido"], "12345")
        self.assertEqual(p["p_data_venda"], "2026-12-31")
        self.assertEqual(p["p_hora_venda"], "19:30:00")
        self.assertEqual(p["p_valor_total"], 208.8)
        self.assertEqual(p["p_itens"][1]["quantidade"], 2)
        self.assertEqual(p["p_itens"][1]["componentes"][0]["quantidade_por_unidade"], 0.5)
        json.dumps(p)

    def test02_divergencia_total(self):
        self.cab["valor_total"] = "208,81"
        with self.assertRaisesRegex(ValueError, "Total divergente"):
            self.payload()

    def test03_meio_incompleto(self):
        self.itens[1]["componentes"].pop()
        with self.assertRaisesRegex(ValueError, "duas metades"):
            self.payload()

    def test04_metade_invalida(self):
        self.itens[1]["componentes"][0]["quantidade_por_unidade"] = "0,4"
        with self.assertRaisesRegex(ValueError, "0,5"):
            self.payload()

    def test05_metade_em_simples(self):
        self.itens[1]["tipo"] = "simples"
        with self.assertRaisesRegex(ValueError, "demais tipos"):
            self.payload()

    def test06_valor_negativo(self):
        self.cab["taxa_entrega"] = "-1"
        with self.assertRaises(ValueError):
            self.payload()

    def test07_casas_decimais(self):
        for x in ("1,001", "1.000,00", "NaN", "Infinity", "1e4", ""):
            with self.subTest(x=x):
                with self.assertRaises(ValueError):
                    decimal_br(x)
        self.assertEqual(decimal_br("0,00"), Decimal("0"))
        self.assertEqual(decimal_br("36.90"), Decimal("36.90"))

    def test08_qtd_fracionaria(self):
        self.itens[0]["quantidade"] = 1.5
        with self.assertRaisesRegex(ValueError, "inteira"):
            self.payload()

    def test09_data_futura(self):
        self.cab["data_venda"] = date(2027, 1, 1)
        with self.assertRaisesRegex(ValueError, "data"):
            self.payload()

    def test10_hora_opcional_e_invalida(self):
        self.cab["hora_venda"] = ""
        self.assertIsNone(self.payload()["p_hora_venda"])
        self.cab["hora_venda"] = "25:30"
        with self.assertRaisesRegex(ValueError, "Hora"):
            self.payload()

    def test11_sem_itens(self):
        self.itens.clear()
        with self.assertRaisesRegex(ValueError, "200 linhas"):
            self.payload()

    def test12_codigo_opcional(self):
        p = self.payload()
        self.assertIsNone(p["p_itens"][0]["material_codigo"])
        self.itens[0]["material_codigo"] = "30001"
        self.assertEqual(self.payload()["p_itens"][0]["material_codigo"], "30001")

    def test13_correcao(self):
        venda = dict(self.cab, id=5, data_venda="2026-12-31", hora_venda="19:30:00", taxa_entrega=7, desconto=2, acrescimo=1, valor_total=208.8)
        itens = copy.deepcopy(self.itens)
        for item in itens:
            item["valor_total_item"] = item["valor_total_item"].replace(",",".")
            for c in item["componentes"]:
                c["quantidade_por_unidade"] = c["quantidade_por_unidade"].replace(",",".")
        draft = rascunho_correcao(venda, itens)
        p = montar_payload(draft["cabecalho"], draft["itens"], draft["substitui"], hoje_ref=DIA)
        self.assertEqual(p["p_substitui_venda_id"], 5)
        self.assertEqual(p["p_valor_total"], 208.8)

    def test14_id_rpc(self):
        self.assertEqual(id_rpc(7), 7)
        self.assertEqual(id_rpc("9"), 9)
        for valor in (None, True, [], 0, -1, 1.5):
            with self.subTest(valor=valor):
                with self.assertRaises(ValueError):
                    id_rpc(valor)

    def test15_limite_componentes(self):
        self.itens[0]["componentes"] *= 101
        with self.assertRaisesRegex(ValueError, "componentes"):
            self.payload()

    def test16_entrada_sem_alterar_fontes(self):
        original = copy.deepcopy(self.itens)
        self.payload()
        self.assertEqual(self.itens, original)

    def test17_valor_maximo(self):
        with self.assertRaises(ValueError):
            decimal_br("100000000")
        self.assertEqual(decimal_br("99999999,99"), Decimal("99999999.99"))

    def test18_descricao_vazia(self):
        self.itens[0]["descricao"] = "  "
        with self.assertRaisesRegex(ValueError, "caracteres"):
            self.payload()

if __name__ == "__main__":
    unittest.main(verbosity=2)
