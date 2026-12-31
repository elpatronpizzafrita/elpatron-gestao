"""El Patrón — custo dos produtos acabados pela ficha técnica vigente."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from database_supabase import conectar_supabase

ORIGENS = {
    "custo_medio_estoque": "Custo médio do estoque",
    "ultimo_custo_entrada": "Último custo de entrada",
}
SITUACOES = {
    "disponivel": "Disponível",
    "estimado": "Estimativa",
    "sem_historico": "Sem histórico de custo",
    "sem_registro_estoque": "Sem registro de estoque",
    "saldo_invalido": "Saldo inválido",
    "custo_medio_invalido": "Custo médio inválido",
    "sem_historico_entrada": "Sem histórico de entrada",
    "ultimo_custo_invalido": "Último custo inválido",
    "componente_invalido": "Componente inválido",
}
CONSUMOS = {"proporcional": "Proporcional", "fixo": "Fixo", "variavel": "Variável"}
GRUPOS = {"010": "ME", "020": "MP", "030": "PA", "180": "PI"}


def inteiro(valor):
    if isinstance(valor, bool):
        raise ValueError("Número inteiro inválido.")
    if isinstance(valor, int):
        n = valor
    elif isinstance(valor, str) and valor.isdigit():
        n = int(valor)
    else:
        raise ValueError("Número inteiro inválido.")
    if n < 0:
        raise ValueError("Número inteiro negativo.")
    return n


def decimal_banco(valor, *, opcional=False, nao_negativo=True):
    if valor is None and opcional:
        return None
    if valor is None or isinstance(valor, bool):
        raise ValueError("Valor numérico inválido.")
    try:
        d = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("Valor numérico inválido.") from exc
    if not d.is_finite() or (nao_negativo and d < 0):
        raise ValueError("Valor numérico inválido.")
    return d


def numero_br(valor, casas=None):
    if valor is None:
        return "—"
    d = decimal_banco(valor, nao_negativo=False)
    if casas is None:
        texto = format(d, ",f")
        if "." in texto:
            texto = texto.rstrip("0").rstrip(".")
    else:
        with localcontext() as ctx:
            ctx.prec = max(50, len(d.as_tuple().digits) + casas + 4)
            d = d.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
            texto = f"{d:,.{casas}f}"
    return texto.replace(",", "#").replace(".", ",").replace("#", ".")


def brl(valor):
    return "—" if valor is None else "R$ " + numero_br(valor, 4)


def data_br(valor):
    if not valor:
        return "—"
    try:
        dt = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
        return dt.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError):
        return "—"


def paginar(criar_consulta, tamanho=200):
    registros = []
    inicio = 0
    while True:
        lote = criar_consulta().range(inicio, inicio + tamanho - 1).execute().data
        if not isinstance(lote, list):
            raise ValueError("Resposta inesperada na consulta ao catálogo.")
        registros.extend(lote)
        if len(lote) < tamanho:
            return registros
        inicio += len(lote)


def carregar_opcoes(cliente, usuario_id):
    materiais = paginar(lambda: cliente.table("materiais")
        .select("codigo,descricao,unidade,grupo,ativo")
        .eq("grupo", "030").eq("ativo", True).order("codigo"))
    fichas = paginar(lambda: cliente.table("fichas_tecnicas")
        .select("id,produto_codigo,versao,quantidade_base,status")
        .eq("usuario_id", usuario_id).eq("status", "ativa").order("id"))
    mats = {
        str(m["codigo"]): m
        for m in materiais if m.get("grupo") == "030" and m.get("ativo") is True
    }
    opcoes = {}
    produtos = set()
    for f in fichas:
        codigo = str(f["produto_codigo"])
        if codigo not in mats or f.get("status") != "ativa":
            continue
        id_ = inteiro(f["id"])
        versao = inteiro(f["versao"])
        if id_ == 0 or versao == 0 or id_ in opcoes or codigo in produtos:
            raise ValueError("Cadastro de fichas vigentes inconsistente.")
        produtos.add(codigo)
        opcoes[id_] = {
            **f,
            "id": id_, "versao": versao, "produto_codigo": codigo,
            "descricao": mats[codigo]["descricao"], "unidade": mats[codigo]["unidade"]
        }
    return dict(sorted(opcoes.items(), key=lambda x: x[1]["produto_codigo"]))


def rotulo_opcao(f):
    return f"{f['produto_codigo']} — {f['descricao']} ({f['unidade']}) · Rev. {f['versao']-1:02d}"


def validar_resultado(resposta, ficha_id, *, produto_codigo=None, versao=None):
    """Valida o contrato da RPC. Não calcula ou substitui nenhum custo."""
    if not isinstance(resposta, dict):
        raise ValueError("A função não retornou um objeto de custo.")
    if inteiro(resposta["ficha_tecnica_id"]) != ficha_id:
        raise ValueError("A ficha retornada é diferente da selecionada.")
    if produto_codigo is not None and resposta["produto_codigo"] != produto_codigo:
        raise ValueError("O produto retornado é diferente do selecionado.")
    v = inteiro(resposta["versao"])
    if v == 0 or inteiro(resposta["revisao"]) != v - 1 or (versao is not None and v != versao):
        raise ValueError("O número de revisão retornado é inconsistente.")
    if resposta.get("criterio") != "custo_da_formulacao_base":
        raise ValueError("Critério de custo não reconhecido.")
    if decimal_banco(resposta["quantidade_base"]) <= 0:
        raise ValueError("Quantidade base inválida.")

    itens = resposta.get("itens")
    if not isinstance(itens, list) or not itens:
        raise ValueError("A função não retornou componentes.")
    codigos = set()
    sem_custo = estimados = 0
    for i in itens:
        if not isinstance(i, dict):
            raise ValueError("Componente inválido na resposta.")
        codigo = i.get("material_codigo")
        if not isinstance(codigo, str) or not codigo.strip() or codigo in codigos:
            raise ValueError("Código de componente ausente ou duplicado.")
        codigos.add(codigo)
        quantidade = decimal_banco(i["quantidade"])
        if quantidade <= 0:
            raise ValueError("Quantidade de componente inválida.")
        custo = decimal_banco(i["custo_unitario"], opcional=True)
        subtotal = decimal_banco(i["subtotal"], opcional=True)
        situacao = i["situacao"]
        origem = i["origem"]
        if situacao not in SITUACOES:
            raise ValueError("Situação de componente não reconhecida.")
        if custo is None:
            sem_custo += 1
            if subtotal is not None or origem is not None or situacao in ("disponivel", "estimado"):
                raise ValueError("Componente sem custo retornado com informação contraditória.")
        else:
            if subtotal is None or origem not in ORIGENS or situacao not in ("disponivel", "estimado"):
                raise ValueError("Componente com custo retornado com informação contraditória.")
            if situacao == "estimado":
                estimados += 1
            if (origem == "ultimo_custo_entrada" or i["tipo_consumo"] == "variavel") and situacao != "estimado":
                raise ValueError("Custo estimado não sinalizado na resposta.")

    if (
        inteiro(resposta["total_componentes"]) != len(itens)
        or inteiro(resposta["componentes_sem_custo"]) != sem_custo
        or inteiro(resposta["componentes_estimados"]) != estimados
    ):
        raise ValueError("Contagem dos componentes inconsistente.")
    parcial = decimal_banco(resposta["custo_parcial_base"], opcional=True)
    total = decimal_banco(resposta["custo_total_base"], opcional=True)
    unitario = decimal_banco(resposta["custo_unitario_pa"], opcional=True)

    if (parcial is None) != (sem_custo == len(itens)):
        raise ValueError("Custo parcial inconsistente.")
    esperada = "incompleto" if sem_custo else ("completo_estimado" if estimados else "completo")
    if resposta["situacao"] != esperada:
        raise ValueError("Situação do custo inconsistente.")
    if sem_custo:
        if total is not None or unitario is not None:
            raise ValueError("Custo final informado apesar de componente sem custo.")
    elif total is None or unitario is None or total != parcial:
        raise ValueError("Custo final inconsistente.")

    return resposta


def consultar_custo(cliente, ficha):
    resultado = cliente.rpc("calcular_custo_pa",
        {"p_ficha_tecnica_id": ficha["id"]}).execute().data
    return validar_resultado(resultado, ficha["id"],
        produto_codigo=ficha["produto_codigo"], versao=ficha["versao"])


def saldo_exibido(valor):
    try:
        return numero_br(valor)
    except ValueError:
        return "—"


def tabela(itens):
    dados = []
    for i in itens:
        grupo = str(i.get("grupo") or "")
        origem = i["origem"]
        dados.append({
            "Código": i["material_codigo"],
            "Componente": i.get("componente") or "Não identificado",
            "Grupo": f"{grupo} — {GRUPOS[grupo]}" if grupo in GRUPOS else grupo,
            "Quantidade": numero_br(i["quantidade"]),
            "Unidade": i.get("unidade") or "—",
            "Consumo": CONSUMOS.get(i["tipo_consumo"], i["tipo_consumo"]),
            "Saldo atual": saldo_exibido(i.get("saldo")),
            "Custo unitário": brl(i["custo_unitario"]),
            "Origem": ORIGENS.get(origem, "—"),
            "Data da última entrada": data_br(i.get("data_ultima_entrada")) if origem == "ultimo_custo_entrada" else "—",
            "Subtotal": brl(i["subtotal"]),
            "Situação": SITUACOES[i["situacao"]],
        })
    return dados


def mostrar_custo(r):
    st.subheader(f"{r['produto']} — Rev. {inteiro(r['revisao']):02d}")
    st.caption(f"Código {r['produto_codigo']} · PA · Ficha técnica vigente")
    a, b, c = st.columns(3)
    a.metric("Quantidade base", f"{numero_br(r['quantidade_base'])} {r['unidade_pa']}")
    b.metric("Custo parcial da base" if r["situacao"] == "incompleto" else "Custo da base",
             brl(r["custo_parcial_base"] if r["situacao"] == "incompleto" else r["custo_total_base"]))
    c.metric(f"Custo por {r['unidade_pa']}", brl(r["custo_unitario_pa"]))

    if r["situacao"] == "incompleto":
        st.warning(
            f"{r['componentes_sem_custo']} de {r['total_componentes']} componentes sem custo. "
            "O valor parcial não representa o custo completo do produto; não utilize para precificação."
        )
    elif r["situacao"] == "completo_estimado":
        st.warning(
            f"Cálculo completo, com {r['componentes_estimados']} componente(s) estimado(s). "
            "A estimativa utiliza último custo de entrada e/ou quantidade variável cadastrada."
        )
    else:
        st.success("Cálculo completo dos componentes da ficha técnica vigente.")

    st.dataframe(tabela(r["itens"]), width="stretch", hide_index=True)
    st.caption("Valores em reais com quatro casas decimais na apresentação. "
        "O cálculo usa a precisão original do banco e a quantidade base do PA, "
        "sem aplicar rendimento padrão ou escalar lotes. Último custo de entrada "
        "é uma estimativa, não um novo custo médio do estoque.")
    st.caption("Custo dos materiais da formulação: não inclui mão de obra, OPEX, "
        "tributos ou outros custos indiretos. Nenhuma ficha ou movimentação é alterada.")


def main():
    st.title("💰 Custos dos produtos acabados")
    try:
        cliente = conectar_supabase()
        user = cliente.auth.get_user().user
        if user is None:
            st.error("Entre no sistema para consultar custos de produtos.")
            return
        if cliente.rpc("eh_administrador").execute().data is not True:
            st.warning("A consulta de custos de PA é restrita aos administradores.")
            return
        opcoes = carregar_opcoes(cliente, str(user.id))
    except Exception as exc:
        print(f"Catálogo de custos: {type(exc).__name__}: {exc}", flush=True)
        st.error("Não foi possível consultar os produtos e permissões. Confira os logs e tente novamente.")
        return

    if not opcoes:
        st.info("Nenhum PA ativo com ficha técnica vigente está disponível.")
        return

    escolha_atual = st.session_state.get("cpa_ficha")
    if escolha_atual is not None and escolha_atual not in opcoes:
        st.session_state.pop("cpa_ficha", None)
    a, b = st.columns([5, 1])
    ficha_id = a.selectbox("Produto acabado / ficha vigente", list(opcoes),
        format_func=lambda id_: rotulo_opcao(opcoes[id_]), key="cpa_ficha")
    b.button("Atualizar custo", key="cpa_atualizar")
    if ficha_id not in opcoes:
        return
    try:
        resultado = consultar_custo(cliente, opcoes[ficha_id])
        mostrar_custo(resultado)
    except Exception as exc:
        print(f"Custo de PA: {type(exc).__name__}: {exc}", flush=True)
        st.error("Não foi possível calcular o custo. A ficha pode ter mudado ou os dados podem estar indisponíveis. "
                 "Atualize a consulta. Nenhum valor final foi assumido.")


if __name__ == "__main__":
    main()
