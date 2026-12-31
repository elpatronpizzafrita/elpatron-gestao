"""El Patrón — custo dos produtos acabados pela ficha técnica vigente."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from datetime import datetime, date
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


# Evolução mensal: a API fornece valores e variações. O Python apresenta
# os resultados e valida o contrato; não recompõe preços nem porcentagens.
MODOS_HIST = {
    "vigente_no_mes": "Revisão vigente em cada mês",
    "ficha_atual": "Ficha atual aplicada a todo o período",
}
ORIGENS_HIST = {
    "media_ponderada_mes": "Média ponderada do mês",
    "ultimo_custo_anterior": "Último custo anterior",
}
SITUACOES_HIST = {
    "completo": "Completo",
    "completo_estimado": "Completo (estimado)",
    "incompleto": "Incompleto",
    "sem_vigencia_comprovada": "Sem vigência comprovada",
    "vigencia_inconsistente": "Vigência inconsistente",
    "ficha_invalida": "Ficha inválida",
}
SITUACOES_ITEM_HIST = {
    "disponivel": "Disponível",
    "estimado": "Estimativa",
    "sem_historico": "Sem histórico",
    "entrada_mes_invalida": "Entrada do mês inválida",
    "ultimo_custo_invalido": "Último custo inválido",
    "componente_invalido": "Componente inválido",
}


def mes_seguinte(mes):
    return date(mes.year + (mes.month == 12), 1 if mes.month == 12 else mes.month + 1, 1)


def lista_meses(inicio, fim):
    if not isinstance(inicio, date) or not isinstance(fim, date):
        raise ValueError("Período inválido.")
    if inicio.day != 1 or fim.day != 1 or inicio > fim:
        raise ValueError("Informe o primeiro e o último mês do período, em ordem.")
    meses = []
    cursor = inicio
    while cursor <= fim:
        meses.append(cursor)
        if len(meses) > 36:
            raise ValueError("Selecione no máximo 36 meses por consulta.")
        cursor = mes_seguinte(cursor)
    return meses


def data_iso(valor):
    if not isinstance(valor, str):
        raise ValueError("Data inesperada na resposta.")
    return date.fromisoformat(valor)


def mes_br(mes):
    if isinstance(mes, str):
        mes = data_iso(mes)
    return mes.strftime("%m/%Y")


def data_dia_br(valor):
    if valor is None:
        return "—"
    return data_iso(valor).strftime("%d/%m/%Y")


def percentual_br(valor):
    if valor is None:
        return "—"
    d = decimal_banco(valor, nao_negativo=False)
    return ("+" if d > 0 else "") + numero_br(d, 2) + "%"


def validar_historico(r, ficha, inicio, fim, modo):
    meses_esperados = lista_meses(inicio, fim)
    if not isinstance(r, dict) or r.get("modo") != modo or modo not in MODOS_HIST:
        raise ValueError("Resposta do histórico inválida.")
    if (r.get("criterio") != "media_ponderada_entradas_mes_ou_ultima_anterior"
        or r.get("timezone") != "America/Sao_Paulo"
        or r.get("historico_recalculavel") is not True
        or r.get("produto_codigo") != ficha["produto_codigo"]
        or inteiro(r["ficha_atual_id"]) != ficha["id"]
        or inteiro(r["revisao_atual"]) != ficha["versao"]-1
        or data_iso(r["mes_inicio"]) != inicio
        or data_iso(r["mes_fim"]) != fim):
        raise ValueError("Histórico retornado diverge da consulta solicitada.")
    linhas = r.get("meses")
    if not isinstance(linhas, list) or len(linhas) != len(meses_esperados):
        raise ValueError("Série mensal incompleta ou duplicada.")

    anterior = None
    for linha, esperado in zip(linhas, meses_esperados):
        if not isinstance(linha, dict) or data_iso(linha["mes"]) != esperado:
            raise ValueError("Mês ausente ou fora da ordem.")
        data_limite = data_iso(linha["data_limite"])
        if not esperado <= data_limite < mes_seguinte(esperado):
            raise ValueError("Data limite do mês inválida.")
        if not isinstance(linha["mes_parcial"], bool):
            raise ValueError("Situação de fechamento do mês inválida.")
        sit = linha["situacao"]
        if sit not in SITUACOES_HIST:
            raise ValueError("Situação mensal desconhecida.")
        itens = linha.get("itens")
        if not isinstance(itens, list):
            raise ValueError("Componentes mensais inválidos.")

        custo = decimal_banco(linha["custo_unitario_pa"], opcional=True)
        total = decimal_banco(linha["custo_total_base"], opcional=True)
        parcial = decimal_banco(linha["custo_parcial_base"], opcional=True)
        variacao = decimal_banco(linha["variacao_percentual"],
                                opcional=True, nao_negativo=False)
        if custo is None or anterior is None or anterior == 0:
            if variacao is not None:
                raise ValueError("Variação percentual sem dois meses comparáveis.")
        elif variacao is None:
            raise ValueError("Variação mensal ausente.")

        if sit in ("sem_vigencia_comprovada", "vigencia_inconsistente"):
            if itens or any(linha.get(k) is not None for k in (
                "ficha_tecnica_id", "revisao", "versao", "quantidade_base",
                "total_componentes", "componentes_sem_custo", "componentes_estimados"
            )) or any(v is not None for v in (custo, total, parcial)):
                raise ValueError("Custo informado sem ficha com vigência comprovada.")
            if modo == "ficha_atual":
                raise ValueError("O modo de ficha atual não retornou uma ficha.")
        elif sit == "ficha_invalida":
            if custo is not None or total is not None or parcial is not None:
                raise ValueError("Ficha inválida contém custo indevido.")
            if linha.get("ficha_tecnica_id") is None or itens:
                raise ValueError("Ficha inválida retornou detalhes inconsistentes.")
        else:
            if decimal_banco(linha["quantidade_base"]) <= 0 or not itens:
                raise ValueError("Formulação mensal inválida.")
            if inteiro(linha["ficha_tecnica_id"]) == 0:
                raise ValueError("Identificador de ficha inválido.")
            if inteiro(linha["versao"]) == 0 or inteiro(linha["revisao"]) != inteiro(linha["versao"])-1:
                raise ValueError("Revisão mensal inválida.")
            if modo == "ficha_atual" and (
                inteiro(linha["ficha_tecnica_id"]) != ficha["id"]
                or inteiro(linha["versao"]) != ficha["versao"]
            ):
                raise ValueError("A formulação fixa mudou durante a consulta.")
            sem_custo = estimados = 0
            codigos = set()
            for item in itens:
                if not isinstance(item, dict):
                    raise ValueError("Componente inválido no histórico.")
                codigo = item["material_codigo"]
                if not isinstance(codigo, str) or not codigo or codigo in codigos:
                    raise ValueError("Código de componente ausente ou repetido.")
                codigos.add(codigo)
                if decimal_banco(item["quantidade"]) <= 0:
                    raise ValueError("Quantidade de componente inválida.")
                c = decimal_banco(item["custo_unitario"], opcional=True)
                sub = decimal_banco(item["subtotal"], opcional=True)
                orig = item["origem"]
                status = item["situacao"]
                if status not in SITUACOES_ITEM_HIST:
                    raise ValueError("Situação de componente desconhecida.")
                if item.get("ultima_data_entrada") is not None:
                    ultima = data_iso(item["ultima_data_entrada"])
                    if ultima > data_limite:
                        raise ValueError("Entrada posterior ao mês analisado.")
                    if orig == "ultimo_custo_anterior" and ultima >= esperado:
                        raise ValueError("Último custo não é anterior ao mês.")
                    if orig == "media_ponderada_mes" and ultima < esperado:
                        raise ValueError("Média do mês contém data anterior.")
                if c is None:
                    sem_custo += 1
                    if sub is not None or orig is not None or status in ("disponivel", "estimado"):
                        raise ValueError("Componente sem custo contém valor indevido.")
                else:
                    if sub is None or orig not in ORIGENS_HIST or status not in ("disponivel", "estimado"):
                        raise ValueError("Componente com custo inconsistente.")
                    if item.get("ultima_data_entrada") is None:
                        raise ValueError("Custo sem data de origem.")
                    if status == "estimado":
                        estimados += 1
                    if (orig == "ultimo_custo_anterior" or item["tipo_consumo"] == "variavel") and status != "estimado":
                        raise ValueError("Estimativa não sinalizada.")
            if (inteiro(linha["total_componentes"]) != len(itens)
                or inteiro(linha["componentes_sem_custo"]) != sem_custo
                or inteiro(linha["componentes_estimados"]) != estimados
                or (parcial is None) != (sem_custo == len(itens))):
                raise ValueError("Componentes e totalização mensal inconsistentes.")
            esperada = "incompleto" if sem_custo else ("completo_estimado" if estimados else "completo")
            if sit != esperada:
                raise ValueError("Situação mensal inconsistente.")
            if sem_custo:
                if custo is not None or total is not None:
                    raise ValueError("Custo final informado apesar de pendências.")
            elif custo is None or total is None or total != parcial:
                raise ValueError("Custo mensal final inconsistente.")

        anterior = custo
    return r


def consultar_historico(cliente, ficha, inicio, fim, modo):
    lista_meses(inicio, fim)
    dados = cliente.rpc("consultar_evolucao_custo_pa", {
        "p_ficha_tecnica_id": ficha["id"],
        "p_mes_inicio": inicio.isoformat(),
        "p_mes_fim": fim.isoformat(),
        "p_modo": modo,
    }).execute().data
    return validar_historico(dados, ficha, inicio, fim, modo)


def tabela_historico(meses, unidade):
    return [{
        "Mês": mes_br(m["mes"]) + (" (parcial)" if m["mes_parcial"] else ""),
        "Revisão": "—" if m["revisao"] is None else f"{inteiro(m['revisao']):02d}",
        f"Custo por {unidade}": brl(m["custo_unitario_pa"]),
        "Variação mensal": percentual_br(m["variacao_percentual"]),
        "Custo parcial da base": brl(m["custo_parcial_base"]) if m["situacao"] == "incompleto" else "—",
        "Sem custo": "—" if m["componentes_sem_custo"] is None else m["componentes_sem_custo"],
        "Estimados": "—" if m["componentes_estimados"] is None else m["componentes_estimados"],
        "Situação": SITUACOES_HIST[m["situacao"]],
    } for m in meses]


def pontos_grafico(meses):
    pontos = []
    segmento = 0
    anterior_valido = False
    for m in meses:
        custo = m["custo_unitario_pa"]
        if custo is None:
            anterior_valido = False
            continue
        if not anterior_valido:
            segmento += 1
        anterior_valido = True
        pontos.append({
            "mes": mes_br(m["mes"]),
            "segmento": str(segmento),
            # Conversão para número apenas na visualização, nunca no cálculo.
            "custo": float(decimal_banco(custo)),
            "custo_br": brl(custo),
            "variacao": (None if m["variacao_percentual"] is None else
                float(decimal_banco(m["variacao_percentual"], nao_negativo=False))),
            "variacao_br": percentual_br(m["variacao_percentual"]),
            "revisao": f"{inteiro(m['revisao']):02d}",
            "situacao": SITUACOES_HIST[m["situacao"]],
            "marcador": ("Mês parcial" if m["mes_parcial"] else
                         "Estimado" if m["situacao"] == "completo_estimado" else "Completo"),
        })
    return pontos


def especificacoes_graficos(meses, unidade):
    pontos = pontos_grafico(meses)
    dominio = [mes_br(m["mes"]) for m in meses]
    x = {
        "field": "mes", "type": "ordinal", "sort": dominio,
        "scale": {"domain": dominio},
        "axis": {"labelAngle": -45 if len(dominio) > 8 else 0}, "title": "Mês",
    }
    tooltip = [
        {"field": "mes", "type": "nominal", "title": "Mês"},
        {"field": "custo_br", "type": "nominal", "title": f"Custo por {unidade}"},
        {"field": "variacao_br", "type": "nominal", "title": "Variação mensal"},
        {"field": "revisao", "type": "nominal", "title": "Revisão"},
        {"field": "situacao", "type": "nominal", "title": "Situação"},
        {"field": "marcador", "type": "nominal", "title": "Período"},
    ]
    custo_spec = None
    variacao_spec = None
    if pontos:
        custo_spec = {
            "height": 280, "data": {"values": pontos},
            "encoding": {
                "x": x,
                "y": {"field": "custo", "type": "quantitative",
                    "title": f"Custo por {unidade} (R$)", "scale": {"zero": False}},
                "tooltip": tooltip,
            },
            "layer": [
                {"mark": {"type": "line", "color": "#2563eb", "strokeWidth": 2.5},
                 "encoding": {"detail": {"field": "segmento", "type": "nominal"}}},
                {"mark": {"type": "point", "filled": True, "size": 70},
                 "encoding": {"color": {"field": "marcador", "type": "nominal",
                    "scale": {"domain": ["Completo", "Estimado", "Mês parcial"],
                              "range": ["#2563eb", "#d97706", "#64748b"]},
                    "legend": {"title": ""}}}},
            ]
        }
        comparaveis = [p for p in pontos if p["variacao"] is not None]
        if comparaveis:
            variacao_spec = {
                "height": 200, "data": {"values": comparaveis},
                "mark": {"type": "bar", "cornerRadiusEnd": 3},
                "encoding": {
                    "x": x, "y": {"field": "variacao", "type": "quantitative",
                        "title": "Variação sobre o mês anterior (%)", "scale": {"zero": True}},
                    "color": {"condition": [
                        {"test": "datum.variacao > 0", "value": "#b91c1c"},
                        {"test": "datum.variacao < 0", "value": "#15803d"}
                    ], "value": "#64748b"},
                    "tooltip": tooltip,
                },
            }
    return custo_spec, variacao_spec


def tabela_detalhe_historico(itens):
    return [{
        "Código": i["material_codigo"],
        "Componente": i.get("componente") or "Não identificado",
        "Quantidade": numero_br(i["quantidade"]),
        "Unidade": i.get("unidade") or "—",
        "Consumo": CONSUMOS.get(i["tipo_consumo"], i["tipo_consumo"]),
        "Entradas no mês": i["total_entradas_mes"],
        "Quantidade recebida/produzida": numero_br(i["quantidade_entrada_mes"]),
        "Custo unitário": brl(i["custo_unitario"]),
        "Origem": ORIGENS_HIST.get(i["origem"], "—"),
        "Última entrada considerada": data_dia_br(i["ultima_data_entrada"]),
        "Subtotal": brl(i["subtotal"]),
        "Situação": SITUACOES_ITEM_HIST[i["situacao"]],
    } for i in itens]


def mostrar_historico(r):
    meses = r["meses"]
    st.subheader("Evolução mensal")
    st.caption(f"{r['produto']} · {MODOS_HIST[r['modo']]} · {mes_br(r['mes_inicio'])} a {mes_br(r['mes_fim'])}")
    if r["modo"] == "ficha_atual":
        st.info(f"Comparação teórica com a Rev. {inteiro(r['revisao_atual']):02d} em todos os meses, "
                "inclusive antes da sua aprovação. Não representa a formulação efetivamente vigente nesses meses.")
    else:
        st.caption("Cada mês utiliza a ficha com vigência comprovada no encerramento daquele mês. "
                   "O custo não é a média ponderada pelas vendas do mês.")

    st.dataframe(tabela_historico(meses, r["unidade_pa"]), width="stretch", hide_index=True)
    completos = sum(m["custo_unitario_pa"] is not None for m in meses)
    st.caption(f"{completos} de {len(meses)} meses com custo completo. "
               "Variações só são apresentadas quando os dois meses consecutivos possuem custo completo "
               "e o anterior é maior que zero.")
    custo_spec, variacao_spec = especificacoes_graficos(meses,r["unidade_pa"])
    if custo_spec is None:
        st.info("Ainda não há custo mensal completo para gerar o gráfico. "
                "Meses sem custo não serão representados por zero.")
    else:
        st.subheader("Custo unitário por mês")
        st.vega_lite_chart(spec=custo_spec, use_container_width=True)
        if variacao_spec is not None:
            st.subheader("Variação percentual mensal")
            st.vega_lite_chart(spec=variacao_spec, use_container_width=True)
        else:
            st.info("Ainda não há dois meses consecutivos comparáveis para o gráfico de variação.")
        st.caption("Lacunas não são interligadas. Valores estimados e do mês corrente são sinalizados.")

    st.subheader("Detalhar mês")
    por_mes = {m["mes"]:m for m in meses}
    chave = f"cpa_hist_detalhe_{r['produto_codigo']}_{r['modo']}_{r['mes_inicio']}_{r['mes_fim']}"
    escolhido = st.selectbox("Mês de referência", list(por_mes), index=len(meses)-1,
        format_func=lambda m: mes_br(m) + (" (parcial)" if por_mes[m]["mes_parcial"] else ""),
        key=chave)
    m = por_mes[escolhido]
    if not m["itens"]:
        st.info(SITUACOES_HIST[m["situacao"]] + " para este mês.")
    else:
        a, b, c = st.columns(3)
        a.metric("Revisão", f"{inteiro(m['revisao']):02d}")
        b.metric("Custo por " + r["unidade_pa"], brl(m["custo_unitario_pa"]))
        c.metric("Variação mensal", percentual_br(m["variacao_percentual"]))
        if m["situacao"] == "incompleto":
            st.warning(f"{m['componentes_sem_custo']} componente(s) sem custo. "
                       "O subtotal conhecido não representa o custo do PA.")
        st.caption(f"Base: {numero_br(m['quantidade_base'])} {r['unidade_pa']} · "
                   f"Dados até {data_dia_br(m['data_limite'])}")
        st.dataframe(tabela_detalhe_historico(m["itens"]), width="stretch", hide_index=True)
    st.caption("Recebimentos: data de recebimento confirmada; PI: data da produção confirmada. "
               "Média ponderada das entradas do mês, com último custo anterior como estimativa na ausência de entradas. "
               "O mês corrente é parcial. O histórico é recalculável: lançamentos retroativos podem alterar meses anteriores. "
               "Não inclui mão de obra, OPEX ou custos indiretos.")


def area_historico(cliente, ficha):
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    atual = hoje.replace(day=1)
    # Lista extensa de competências; o limite de 36 aplica-se à consulta,
    # não a quão antigo um mês pode ser.
    opcoes = []
    cursor = date(2000,1,1)
    while cursor <= atual:
        opcoes.append(cursor)
        cursor = mes_seguinte(cursor)
    a, b, c = st.columns([1,1,2])
    inicio = a.selectbox("Mês inicial", opcoes, index=max(0,len(opcoes)-2),
        format_func=mes_br, key="cpa_hist_inicio")
    fim = b.selectbox("Mês final", opcoes, index=len(opcoes)-1,
        format_func=mes_br, key="cpa_hist_fim")
    modo = c.selectbox("Critério da ficha técnica", list(MODOS_HIST),
        format_func=lambda m: MODOS_HIST[m], key="cpa_hist_modo")
    try:
        lista_meses(inicio,fim)
    except ValueError as exc:
        st.warning(str(exc))
        return
    try:
        r = consultar_historico(cliente,ficha,inicio,fim,modo)
        mostrar_historico(r)
    except Exception as exc:
        print(f"Histórico de custo PA: {type(exc).__name__}: {exc}", flush=True)
        st.error("Não foi possível consultar o histórico. Confira a conexão e atualize a consulta. "
                 "Nenhum valor final foi assumido.")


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

    area = st.radio("Área", ["Custo atual", "Evolução de custos"],
                    horizontal=True, label_visibility="collapsed", key="cpa_area")
    escolha_atual = st.session_state.get("cpa_ficha")
    if escolha_atual is not None and escolha_atual not in opcoes:
        st.session_state.pop("cpa_ficha", None)
    a, b = st.columns([5, 1])
    ficha_id = a.selectbox("Produto acabado / ficha vigente", list(opcoes),
        format_func=lambda id_: rotulo_opcao(opcoes[id_]), key="cpa_ficha")
    b.button("Atualizar custo", key="cpa_atualizar")
    if ficha_id not in opcoes:
        return
    if area == "Evolução de custos":
        area_historico(cliente, opcoes[ficha_id])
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
