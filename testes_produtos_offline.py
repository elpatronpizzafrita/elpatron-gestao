"""Testes da interface de custos, sem acesso ao Supabase ou ao Streamlit."""
import copy
import importlib.util
from pathlib import Path
import sys
import types
import unittest

sys.modules["streamlit"] = types.ModuleType("streamlit")
db = types.ModuleType("database_supabase")
db.conectar_supabase = lambda: None
sys.modules["database_supabase"] = db
spec = importlib.util.spec_from_file_location(
    "custos_produtos", Path(__file__).with_name("custos_produtos.py")
)
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)


def item(codigo="180000", **changes):
    return {
        "material_codigo": codigo,
        "componente": "Frango Cozido e Desfiado",
        "grupo": "180",
        "unidade": "kg",
        "quantidade": 0.18,
        "tipo_consumo": "proporcional",
        "saldo": 6.2,
        "custo_unitario": 34.53367741935484,
        "subtotal": 6.216061935483871,
        "origem": "custo_medio_estoque",
        "situacao": "disponivel",
        **changes,
    }


def resposta_incompleta():
    return {
        "ficha_tecnica_id": 18,
        "produto_codigo": "30000",
        "produto": "Pizza Frita Teste",
        "versao": 2,
        "revisao": 1,
        "quantidade_base": 1,
        "unidade_pa": "un",
        "rendimento_padrao": None,
        "criterio": "custo_da_formulacao_base",
        "situacao": "incompleto",
        "total_componentes": 2,
        "componentes_sem_custo": 1,
        "componentes_estimados": 0,
        "custo_parcial_base": 6.216061935483871,
        "custo_total_base": None,
        "custo_unitario_pa": None,
        "itens": [
            item(),
            item("20010", componente="Mussarela", quantidade=0.16, grupo="020",
                 saldo=None, custo_unitario=None, subtotal=None,
                 origem=None, situacao="sem_historico"),
        ]
    }


def resposta_completa():
    r = resposta_incompleta()
    r["itens"][1] = item("20010", componente="Mussarela", quantidade=0.16,
        grupo="020", saldo=1, custo_unitario=20, subtotal=3.2)
    r.update(situacao="completo", componentes_sem_custo=0,
             custo_parcial_base=9.416061935483871,
             custo_total_base=9.416061935483871,
             custo_unitario_pa=9.416061935483871)
    return r


class TestesCustos(unittest.TestCase):
    def test_incompleto_real(self):
        r = resposta_incompleta()
        self.assertIs(cp.validar_resultado(r, 18, produto_codigo="30000", versao=2), r)
        self.assertIsNone(r["custo_unitario_pa"])
        self.assertEqual(cp.brl(r["custo_parcial_base"]), "R$ 6,2161")

    def test_custo_final_incompleto_bloqueado(self):
        r = resposta_incompleta()
        r["custo_unitario_pa"] = 6.2161
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18)

    def test_completo(self):
        r = resposta_completa()
        self.assertEqual(cp.validar_resultado(r, 18)["situacao"], "completo")

    def test_estimativa_ultimo_custo(self):
        r = resposta_completa()
        r["itens"][1].update(origem="ultimo_custo_entrada", situacao="estimado", saldo=0,
            data_ultima_entrada="2026-12-30T17:07:24.885612+00:00")
        r.update(situacao="completo_estimado", componentes_estimados=1)
        cp.validar_resultado(r, 18)
        self.assertEqual(cp.tabela(r["itens"])[1]["Origem"], "Último custo de entrada")
        self.assertEqual(cp.tabela(r["itens"])[1]["Data da última entrada"], "30/12/2026 14:07")

    def test_estimativa_variavel(self):
        r = resposta_completa()
        r["itens"][0].update(tipo_consumo="variavel", situacao="estimado")
        r.update(situacao="completo_estimado", componentes_estimados=1)
        cp.validar_resultado(r, 18)

    def test_variavel_nao_sinalizado_rejeitado(self):
        r = resposta_completa()
        r["itens"][0]["tipo_consumo"] = "variavel"
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18)

    def test_ausencia_de_todos_custos(self):
        r = resposta_incompleta()
        r["itens"][0].update(origem=None, situacao="sem_historico", custo_unitario=None, subtotal=None)
        r.update(componentes_sem_custo=2, custo_parcial_base=None)
        self.assertIsNone(cp.validar_resultado(r, 18)["custo_parcial_base"])

    def test_zero_real_nao_e_custo_ausente(self):
        r = resposta_completa()
        for i in r["itens"]:
            i.update(custo_unitario=0, subtotal=0)
        r.update(custo_parcial_base=0, custo_total_base=0, custo_unitario_pa=0)
        cp.validar_resultado(r, 18)
        self.assertEqual(cp.brl(r["custo_unitario_pa"]), "R$ 0,0000")
        self.assertEqual(cp.brl(None), "—")

    def test_revisao_e_ficha_diferentes(self):
        r = resposta_incompleta()
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 17)
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18, versao=1)
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18, produto_codigo="30001")

    def test_totalizacao_inconsistente(self):
        r = resposta_completa()
        r["custo_total_base"] = None
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18)

    def test_contagem_inconsistente(self):
        r = resposta_incompleta()
        r["componentes_sem_custo"] = 0
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18)

    def test_resposta_malformada(self):
        for r in (None, [], "erro"):
            with self.subTest(r=r), self.assertRaises(ValueError):
                cp.validar_resultado(r, 18)

    def test_duplicidade_material(self):
        r = resposta_incompleta()
        r["itens"][1]["material_codigo"] = "180000"
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18)

    def test_numericos_invalidos(self):
        for v in (None, True, "-1", "NaN", "Infinity", "abc"):
            with self.subTest(v=v), self.assertRaises(ValueError):
                cp.decimal_banco(v)

    def test_formato_brasileiro(self):
        self.assertEqual(cp.numero_br("0.1800"), "0,18")
        self.assertEqual(cp.brl("1234.56785"), "R$ 1.234,5679")
        self.assertEqual(cp.numero_br("6.2"), "6,2")
        self.assertEqual(cp.tabela(resposta_incompleta()["itens"])[1]["Subtotal"], "—")

    def test_rotulo_rev00(self):
        self.assertEqual(cp.rotulo_opcao({"produto_codigo":"30000", "descricao":"Pizza",
            "unidade":"un", "versao":1}), "30000 — Pizza (un) · Rev. 00")

    def test_rpc_somente_leitura_id_correto(self):
        chamadas = []
        class Cliente:
            def rpc(self, nome, args):
                chamadas.append((nome, args))
                return types.SimpleNamespace(execute=lambda: types.SimpleNamespace(data=resposta_incompleta()))
        r = cp.consultar_custo(Cliente(), {"id":18, "versao":2, "produto_codigo":"30000"})
        self.assertEqual(r["situacao"], "incompleto")
        self.assertEqual(chamadas, [("calcular_custo_pa", {"p_ficha_tecnica_id":18})])

    def test_catalogo_filtra_pa_ativo_e_ficha_vigente(self):
        mats = [
            {"codigo":"30000","descricao":"Pizza","unidade":"un","grupo":"030","ativo":True},
            {"codigo":"30001","descricao":"Pizza inativa","unidade":"un","grupo":"030","ativo":False},
            {"codigo":"180000","descricao":"Frango","unidade":"kg","grupo":"180","ativo":True}
        ]
        fichas = [
            {"id":18,"produto_codigo":"30000","versao":2,"status":"ativa"},
            {"id":17,"produto_codigo":"30000","versao":1,"status":"inativa"},
            {"id":19,"produto_codigo":"30001","versao":1,"status":"ativa"},
            {"id":1,"produto_codigo":"180000","versao":1,"status":"ativa"},
        ]
        class Cliente:
            def table(self, nome):
                self.nome = nome
                return self
            def select(self, campos): return self
            def eq(self, campo, valor): return self
            def order(self, campo): return self
            def range(self, a, b): return self
            def execute(self):
                return types.SimpleNamespace(data=copy.deepcopy(mats if self.nome == "materiais" else fichas))
        opcoes = cp.carregar_opcoes(Cliente(), "usuario-teste")
        self.assertEqual(list(opcoes), [18])

    def test_status_estimativa_fallback_indevido(self):
        r = resposta_completa()
        r["itens"][1]["origem"] = "ultimo_custo_entrada"
        with self.assertRaises(ValueError):
            cp.validar_resultado(r, 18)

    def test_saldo_invalido_nao_quebra_detalhe(self):
        r = resposta_incompleta()
        r["itens"][1]["saldo"] = "NaN"
        r["itens"][1]["situacao"] = "saldo_invalido"
        cp.validar_resultado(r, 18)
        self.assertEqual(cp.tabela(r["itens"])[1]["Saldo atual"], "—")


if __name__ == "__main__":
    unittest.main(verbosity=2)
