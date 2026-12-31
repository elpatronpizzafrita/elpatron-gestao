"""Testes de apresentação mensal; sem banco de dados, Streamlit ou compras fictícias."""
import copy
from datetime import date, timedelta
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
    "custos_produtos", Path(__file__).with_name("custos_produtos.py"))
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)

FICHA = {"id":18,"versao":2,"produto_codigo":"30000"}
NOV = date(2026,11,1)
DEZ = date(2026,12,1)
JAN = date(2027,1,1)


def item(codigo, mes, **dados):
    return {
        "material_codigo":codigo,
        "componente":"Frango" if codigo=="180000" else "Mussarela",
        "grupo":"180" if codigo=="180000" else "020",
        "unidade":"kg","quantidade":0.18 if codigo=="180000" else 0.16,
        "tipo_consumo":"proporcional","componente_ativo":True,"controla_estoque":True,
        "situacao":"sem_historico","origem":None,"custo_unitario":None,"subtotal":None,
        "total_entradas_mes":0,"quantidade_entrada_mes":0,"ultima_data_entrada":None,
        **dados
    }


def mes_ficha(mes, *, total=None, parcial=None, variacao=None, itens=None,
              estimados=0, revisao=1, ficha=18, mes_parcial=False):
    if itens is None:
        itens = [item("180000",mes), item("20010",mes)]
    sem = sum(i["custo_unitario"] is None for i in itens)
    return {
        "mes":mes.isoformat(),"data_limite":(cp.mes_seguinte(mes)-timedelta(days=1)).isoformat(),
        "mes_parcial":mes_parcial,"ficha_tecnica_id":ficha,"versao":revisao+1,"revisao":revisao,
        "quantidade_base":1,"situacao":"incompleto" if sem else (
            "completo_estimado" if estimados else "completo"),
        "total_componentes":len(itens),"componentes_sem_custo":sem,
        "componentes_estimados":estimados,"custo_parcial_base":parcial,
        "custo_total_base":total,"custo_unitario_pa":total,
        "variacao_percentual":variacao,"itens":itens
    }


def mes_sem_ficha(mes):
    return {
        "mes":mes.isoformat(),"data_limite":(cp.mes_seguinte(mes)-timedelta(days=1)).isoformat(),
        "mes_parcial":False,"ficha_tecnica_id":None,"versao":None,"revisao":None,
        "quantidade_base":None,"situacao":"sem_vigencia_comprovada",
        "total_componentes":None,"componentes_sem_custo":None,"componentes_estimados":None,
        "custo_parcial_base":None,"custo_total_base":None,"custo_unitario_pa":None,
        "variacao_percentual":None,"itens":[]
    }


def dezembro_real():
    return mes_ficha(DEZ, parcial=6.216061935483871, mes_parcial=True, itens=[
        item("180000",DEZ, situacao="disponivel",origem="media_ponderada_mes",
             custo_unitario=34.53367741935484,subtotal=6.216061935483871,
             total_entradas_mes=3,quantidade_entrada_mes=6.2,ultima_data_entrada="2026-12-30"),
        item("20010",DEZ)
    ])


def completo(mes,custo,variacao=None,estimado=False,parcial=False):
    # Valores artificiais exclusivamente para testes da apresentação.
    orig = "ultimo_custo_anterior" if estimado else "media_ponderada_mes"
    ultima = (mes-timedelta(days=1) if estimado else mes).isoformat()
    return mes_ficha(mes,total=custo,parcial=custo,variacao=variacao,
        estimados=int(estimado),mes_parcial=parcial, itens=[
            item("180000",mes,situacao="estimado" if estimado else "disponivel",
                origem=orig,quantidade=1,custo_unitario=custo,subtotal=custo,
                ultima_data_entrada=ultima,total_entradas_mes=0 if estimado else 1,
                quantidade_entrada_mes=0 if estimado else 6.2)
        ])


def resposta(meses,modo="vigente_no_mes"):
    return {
        "produto_codigo":"30000","produto":"Pizza Frita Teste","unidade_pa":"un",
        "ficha_atual_id":18,"revisao_atual":1,"modo":modo,
        "criterio":"media_ponderada_entradas_mes_ou_ultima_anterior",
        "timezone":"America/Sao_Paulo","historico_recalculavel":True,
        "mes_inicio":meses[0]["mes"],"mes_fim":meses[-1]["mes"],"meses":meses
    }


class TestesEvolucao(unittest.TestCase):
    def test_historico_real_sem_ficha_e_incompleto(self):
        r = resposta([mes_sem_ficha(NOV), dezembro_real()])
        self.assertIs(cp.validar_historico(r,FICHA,NOV,DEZ,"vigente_no_mes"),r)
        self.assertEqual(cp.tabela_historico(r["meses"],"un")[1]["Custo por un"],"—")

    def test_ficha_atual_aplicada_antes_da_aprovacao(self):
        r = resposta([mes_ficha(NOV),dezembro_real()],"ficha_atual")
        cp.validar_historico(r,FICHA,NOV,DEZ,"ficha_atual")
        self.assertEqual(cp.tabela_historico(r["meses"],"un")[0]["Revisão"],"01")

    def test_nao_grafica_custos_parciais(self):
        r = resposta([mes_ficha(NOV),dezembro_real()],"ficha_atual")
        self.assertEqual(cp.pontos_grafico(r["meses"]),[])
        self.assertEqual(cp.especificacoes_graficos(r["meses"],"un"),(None,None))

    def test_custos_completos_variacao(self):
        r = resposta([completo(NOV,10),completo(DEZ,12,20)])
        cp.validar_historico(r,FICHA,NOV,DEZ,"vigente_no_mes")
        self.assertEqual(cp.tabela_historico(r["meses"],"un")[1]["Variação mensal"],"+20,00%")
        linha, barras = cp.especificacoes_graficos(r["meses"],"un")
        self.assertIsNotNone(linha)
        self.assertEqual(len(barras["data"]["values"]),1)
        self.assertEqual(barras["data"]["values"][0]["variacao"],20)

    def test_lacuna_nao_conecta_meses(self):
        r = resposta([completo(NOV,10),dezembro_real(),completo(JAN,12)])
        cp.validar_historico(r,FICHA,NOV,JAN,"vigente_no_mes")
        pontos = cp.pontos_grafico(r["meses"])
        self.assertNotEqual(pontos[0]["segmento"],pontos[1]["segmento"])
        linha,barras = cp.especificacoes_graficos(r["meses"],"un")
        self.assertEqual(linha["encoding"]["x"]["scale"]["domain"],["11/2026","12/2026","01/2027"])
        self.assertEqual(linha["layer"][0]["encoding"]["detail"]["field"],"segmento")
        self.assertIsNone(barras)

    def test_custo_zero_e_graficado(self):
        r = resposta([completo(NOV,0),completo(DEZ,12)])
        cp.validar_historico(r,FICHA,NOV,DEZ,"vigente_no_mes")
        self.assertEqual(cp.pontos_grafico(r["meses"])[0]["custo"],0)
        self.assertIsNone(r["meses"][1]["variacao_percentual"])

    def test_custo_estimado_e_mes_parcial(self):
        r = resposta([completo(NOV,10,estimado=True),completo(DEZ,12,20,parcial=True)])
        cp.validar_historico(r,FICHA,NOV,DEZ,"vigente_no_mes")
        self.assertEqual([p["marcador"] for p in cp.pontos_grafico(r["meses"])],["Estimado","Mês parcial"])

    def test_entrada_futura_bloqueada(self):
        r = resposta([dezembro_real()])
        r["meses"][0]["itens"][0]["ultima_data_entrada"]="2027-01-01"
        with self.assertRaises(ValueError):
            cp.validar_historico(r,FICHA,DEZ,DEZ,"vigente_no_mes")

    def test_fallback_do_proprio_mes_bloqueado(self):
        r = resposta([completo(DEZ,10,estimado=True)])
        r["meses"][0]["itens"][0]["ultima_data_entrada"]="2026-12-01"
        with self.assertRaises(ValueError):
            cp.validar_historico(r,FICHA,DEZ,DEZ,"vigente_no_mes")

    def test_nao_permite_custo_final_incompleto(self):
        r = resposta([dezembro_real()])
        r["meses"][0]["custo_unitario_pa"]=6.2161
        with self.assertRaises(ValueError):
            cp.validar_historico(r,FICHA,DEZ,DEZ,"vigente_no_mes")

    def test_variacao_indevida_em_lacuna(self):
        r = resposta([dezembro_real(),completo(JAN,10,4)])
        with self.assertRaises(ValueError):
            cp.validar_historico(r,FICHA,DEZ,JAN,"vigente_no_mes")

    def test_variacao_ausente_quando_comparavel(self):
        r = resposta([completo(NOV,10),completo(DEZ,12)])
        with self.assertRaises(ValueError):
            cp.validar_historico(r,FICHA,NOV,DEZ,"vigente_no_mes")

    def test_limite_36_meses(self):
        self.assertEqual(len(cp.lista_meses(date(2024,1,1),DEZ)),36)
        with self.assertRaises(ValueError):
            cp.lista_meses(date(2023,12,1),DEZ)

    def test_periodo_invertido_e_dia_invalido(self):
        for inicio,fim in [(DEZ,NOV),(date(2026,11,2),DEZ)]:
            with self.subTest(inicio=inicio),self.assertRaises(ValueError):
                cp.lista_meses(inicio,fim)

    def test_sequencia_mes_ano(self):
        self.assertEqual(cp.lista_meses(NOV,JAN),[NOV,DEZ,JAN])

    def test_falta_mes_na_resposta(self):
        r = resposta([completo(NOV,10),completo(JAN,12)])
        with self.assertRaises(ValueError):
            cp.validar_historico(r,FICHA,NOV,JAN,"vigente_no_mes")

    def test_formula_fixa_nao_muda_revisao(self):
        r = resposta([completo(NOV,10),completo(DEZ,12,20)],"ficha_atual")
        r["meses"][0].update(ficha_tecnica_id=17,versao=1,revisao=0)
        with self.assertRaises(ValueError):
            cp.validar_historico(r,FICHA,NOV,DEZ,"ficha_atual")

    def test_historico_permite_revisao_anterior(self):
        r = resposta([completo(NOV,10),completo(DEZ,12,20)])
        r["meses"][0].update(ficha_tecnica_id=17,versao=1,revisao=0)
        cp.validar_historico(r,FICHA,NOV,DEZ,"vigente_no_mes")
        self.assertEqual(cp.tabela_historico(r["meses"],"un")[0]["Revisão"],"00")

    def test_detalhe_do_mes_real(self):
        t = cp.tabela_detalhe_historico(dezembro_real()["itens"])
        self.assertEqual(t[0]["Origem"],"Média ponderada do mês")
        self.assertEqual(t[0]["Entradas no mês"],3)
        self.assertEqual(t[0]["Subtotal"],"R$ 6,2161")
        self.assertEqual(t[0]["Última entrada considerada"],"30/12/2026")
        self.assertEqual(t[1]["Custo unitário"],"—")

    def test_rpc_argumentos_exatos(self):
        chamadas = []
        class Cliente:
            def rpc(self,nome,args):
                chamadas.append((nome,args))
                return types.SimpleNamespace(execute=lambda:types.SimpleNamespace(
                    data=resposta([mes_sem_ficha(NOV),dezembro_real()])))
        cp.consultar_historico(Cliente(),FICHA,NOV,DEZ,"vigente_no_mes")
        self.assertEqual(chamadas,[("consultar_evolucao_custo_pa",{
            "p_ficha_tecnica_id":18,"p_mes_inicio":"2026-11-01",
            "p_mes_fim":"2026-12-01","p_modo":"vigente_no_mes"
        })])


if __name__=="__main__":
    unittest.main(verbosity=2)
