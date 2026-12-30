import sys,types,importlib.util,unittest
from decimal import Decimal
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


st=types.ModuleType("streamlit")
st.session_state={}
st.secrets={}
sys.modules["streamlit"]=st
db=types.ModuleType("database_supabase")
db.conectar_supabase=lambda: None
sys.modules["database_supabase"]=db
path=Path(__file__).parent/"fichas_tecnicas.py"
spec=importlib.util.spec_from_file_location("ft",path)
ft=importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft)
def estoque(codigo, saldo, custo, valor):
    return dict(material_codigo=codigo, saldo=saldo, custo_medio=custo, valor_estoque=valor)

class Testes(unittest.TestCase):
    def setUp(self):
        st.session_state.clear()
        self.mats={
            "180000":{"codigo":"180000","descricao":"Frango","grupo":"180","unidade":"kg","ativo":True,"controla_estoque":True},
            "30000":{"codigo":"30000","descricao":"Pizza","grupo":"030","unidade":"un","ativo":True,"controla_estoque":False},
            "20066":{"codigo":"20066","descricao":"Frango cru","grupo":"020","unidade":"kg","ativo":True,"controla_estoque":True},
            "10007":{"codigo":"10007","descricao":"Embalagem","grupo":"010","unidade":"un","ativo":True,"controla_estoque":True},
        }
        self.f={"id":7,"produto_codigo":"180000","versao":2,"controle_edicao":4,"status":"rascunho",
                "descricao":None,"quantidade_base":"2.000","rendimento_padrao":None}
        self.items=[{"material_codigo":"20066","quantidade":"2.000","tipo_consumo":"proporcional","ingrediente_referencia":True},
                    {"material_codigo":"10007","quantidade":"1","tipo_consumo":"variavel","ingrediente_referencia":False}]
    def test_decimal_virgula_ponto(self):
        self.assertEqual(ft.decimal_br("0,125000"),Decimal("0.125"))
        self.assertEqual(ft.decimal_br("2.400"),Decimal("2.4"))
    def test_decimal_rejeita_invalidos(self):
        for v in ["0","-1","NaN","Infinity","1,2.3","1e9","1.000,20","0,0000001",""]:
            with self.subTest(v=v):
                with self.assertRaises(ValueError): ft.decimal_br(v)
    def test_rendimento_opcional(self):
        self.assertIsNone(ft.decimal_br("",opcional=True))
    def test_json_numeric(self):
        self.assertEqual(ft.numero_json(Decimal("0.123456")),0.123456)
        self.assertIsInstance(ft.numero_json(Decimal("1")),int)
        with self.assertRaises(ValueError):ft.numero_json(Decimal("123456789012345678.123456"))
    def test_revisao_zero(self):
        self.assertEqual(ft.revisao(1),"00")
        self.assertEqual(ft.revisao(11),"10")
    def test_quantidade_exibida(self):
        self.assertEqual(ft.numero_br("2.000"),"2")
        self.assertEqual(ft.numero_br("0.005000"),"0,005")
    def test_id_rpc(self):
        self.assertEqual(ft.id_rpc(7),7)
        for v in [None,True,[],{"id":7},0]:
            with self.assertRaises(ValueError):ft.id_rpc(v)
    def test_editor_preserva_token_original(self):
        work=ft.iniciar_editor(self.mats["180000"],ficha=self.f,itens=self.items)
        p,s,errs=ft.validar_editor(work,self.mats)
        self.assertEqual(errs,[])
        self.assertEqual(p["p_controle_edicao"],4)
        work["itens"]["20066"]["quantidade"]="2,1"
        p,s,errs=ft.validar_editor(work,self.mats)
        self.assertEqual(p["p_controle_edicao"],4)
        self.assertNotEqual(s,work["original"])
        self.assertTrue(ft.estado_desatualizado(work,{7:{**self.f,"controle_edicao":5}}))
    def test_igualdade_canonica(self):
        work=ft.iniciar_editor(self.mats["180000"],ficha=self.f,itens=self.items)
        p,s,e=ft.validar_editor(work,self.mats)
        self.assertEqual(s,work["original"])
        self.assertEqual(ft.pendencias_aprovacao(work,p),[])
    def test_pi_referencia_incoerente(self):
        work=ft.iniciar_editor(self.mats["180000"],ficha=self.f,itens=self.items)
        work["base"]="3"
        p,s,e=ft.validar_editor(work,self.mats)
        self.assertTrue(ft.pendencias_aprovacao(work,p))
        work["ref"]=None
        p,s,e=ft.validar_editor(work,self.mats)
        self.assertTrue(ft.pendencias_aprovacao(work,p))
    def test_pa_sem_referencia(self):
        work=ft.iniciar_editor(self.mats["30000"])
        work["itens"]={"180000":{"quantidade":"0,180","tipo":"proporcional"},
                       "10007":{"quantidade":"1","tipo":"proporcional"}}
        p,s,e=ft.validar_editor(work,self.mats)
        self.assertEqual(e,[])
        self.assertIsNone(p["p_ficha_tecnica_id"])
        self.assertIsNone(p["p_controle_edicao"])
        self.assertEqual(ft.pendencias_aprovacao(work,p),[])
        self.assertTrue(all(not i["ingrediente_referencia"] for i in p["p_itens"]))
    def test_rascunho_vazio_permitido(self):
        work=ft.iniciar_editor(self.mats["30000"])
        p,s,e=ft.validar_editor(work,self.mats)
        self.assertEqual(p["p_itens"],[])
        self.assertTrue(ft.pendencias_aprovacao(work,p))
    def test_inativo_auto_e_custo(self):
        work=ft.iniciar_editor(self.mats["30000"])
        work["itens"]={"30000":{"quantidade":"1","tipo":"proporcional"}}
        p,s,e=ft.validar_editor(work,self.mats)
        self.assertIsNone(p)
        self.assertNotEqual(e,[])
        self.assertFalse(ft.material_utilizavel("20066","30000",{**self.mats,"20066":{**self.mats["20066"],"ativo":False}}))
        work["itens"]={"180000":{"quantidade":"0,18","tipo":"proporcional"}}
        p,s,e=ft.validar_editor(work,self.mats)
        self.assertFalse(any("custo" in k for k in p))
        self.assertFalse(any("custo" in k for item in p["p_itens"] for k in item))
    def test_stale_status(self):
        work=ft.iniciar_editor(self.mats["180000"],ficha=self.f,itens=self.items)
        self.assertFalse(ft.estado_desatualizado(work,{7:self.f}))
        self.assertTrue(ft.estado_desatualizado(work,{7:{**self.f,"status":"ativa"}}))
        self.assertTrue(ft.estado_desatualizado(work,{}))
        novo=ft.iniciar_editor(self.mats["30000"])
        self.assertTrue(ft.estado_desatualizado(novo,{1:{"produto_codigo":"30000"}}))
    def test_flag_aprovacao(self):
        import os
        before=os.environ.pop("ELPATRON_FT_HABILITAR_APROVACAO",None)
        try:
            self.assertFalse(ft.aprovacao_habilitada())
            os.environ["ELPATRON_FT_HABILITAR_APROVACAO"]="1"
            self.assertTrue(ft.aprovacao_habilitada())
        finally:
            os.environ.pop("ELPATRON_FT_HABILITAR_APROVACAO",None)
            if before is not None: os.environ["ELPATRON_FT_HABILITAR_APROVACAO"]=before

if __name__=="__main__":
    unittest.main(verbosity=2)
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
