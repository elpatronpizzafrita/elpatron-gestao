"""El Patrón — custos e evolução de preços de PA, MP, ME e PI."""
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
        mostrar_impactos_pa(r)
    except Exception as exc:
        print(f"Histórico de custo PA: {type(exc).__name__}: {exc}", flush=True)
        st.error("Não foi possível consultar o histórico. Confira a conexão e atualize a consulta. "
                 "Nenhum valor final foi assumido.")


# Consulta gerencial de materiais, sem dependência de uma ficha técnica de PA.
GRUPOS_HIST_MAT = {"todos": "Todos — ME / MP / PI", "010": "010 — ME",
                   "020": "020 — MP", "180": "180 — PI"}


def validar_historico_materiais(r, grupo, inicio, fim, fornecedor=None):
    esperados = lista_meses(inicio, fim)
    if (not isinstance(r, dict) or r.get("grupo") != grupo
        or r.get("fornecedor_id") != fornecedor
        or r.get("mes_inicio") != inicio.isoformat() or r.get("mes_fim") != fim.isoformat()
        or r.get("criterio") != "media_ponderada_entradas_mes_ou_ultima_anterior"
        or r.get("timezone") != "America/Sao_Paulo"):
        raise ValueError("Identificação do histórico de materiais incompatível.")
    if not isinstance(r.get("materiais"), list) or not isinstance(r.get("fornecedores"), list):
        raise ValueError("Catálogo de materiais inválido.")
    fornecedores = set()
    for f in r["fornecedores"]:
        id_ = inteiro(f["id"])
        if id_ == 0 or id_ in fornecedores or not isinstance(f["nome"], str):
            raise ValueError("Fornecedor inválido ou repetido.")
        fornecedores.add(id_)
    if fornecedor is not None and fornecedor not in fornecedores:
        raise ValueError("Fornecedor não está disponível para a consulta.")
    codigos = set()
    for material in r["materiais"]:
        codigo = material["codigo"]
        if not isinstance(codigo, str) or not codigo or codigo in codigos:
            raise ValueError("Código de material inválido ou repetido.")
        codigos.add(codigo)
        if (material["grupo"] not in ("010", "020", "180")
            or (grupo != "todos" and material["grupo"] != grupo)):
            raise ValueError("Grupo de material incompatível.")
        meses = material["meses"]
        if not isinstance(meses, list) or len(meses) != len(esperados):
            raise ValueError("Série de material incompleta.")
        anterior = None
        sit_anterior = None
        for mes, esperado in zip(meses, esperados):
            if data_iso(mes["mes"]) != esperado:
                raise ValueError("Mês fora de sequência.")
            limite = data_iso(mes["data_limite"])
            if not esperado <= limite < mes_seguinte(esperado) or not isinstance(mes["mes_parcial"], bool):
                raise ValueError("Limite mensal inválido.")
            custo = decimal_banco(mes["custo_unitario"], opcional=True)
            variacao = decimal_banco(mes["variacao_percentual"], opcional=True, nao_negativo=False)
            situacao, origem = mes["situacao"], mes["origem"]
            if situacao not in ("disponivel","estimado","sem_historico","entrada_mes_invalida","ultimo_custo_invalido"):
                raise ValueError("Situação do custo inválida.")
            if custo is None:
                if origem is not None or situacao in ("disponivel","estimado"):
                    raise ValueError("Custo ausente apresentado como disponível.")
            elif ((situacao,origem) not in (("disponivel","media_ponderada_mes"),
                        ("estimado","ultimo_custo_anterior"))):
                raise ValueError("Origem do custo inválida.")
            if (variacao is not None) != (custo is not None and anterior is not None and anterior > 0):
                raise ValueError("Variação sem custos comparáveis.")
            esperado_est = None if variacao is None else (
                situacao == "estimado" or sit_anterior == "estimado")
            if mes["variacao_estimada"] is not esperado_est:
                raise ValueError("Variação estimada não identificada.")
            entradas = mes["entradas_consideradas"]
            total = inteiro(mes["total_entradas_mes"])
            qtd = decimal_banco(mes["quantidade_entrada_mes"], opcional=True)
            if not isinstance(entradas,list) or len(entradas) != (
                total if total else int(situacao in ("estimado","ultimo_custo_invalido"))):
                raise ValueError("Rastreabilidade mensal inconsistente.")
            if situacao == "disponivel" and (total == 0 or qtd is None or qtd <= 0):
                raise ValueError("Média mensal sem entradas válidas.")
            if situacao == "entrada_mes_invalida" and (not total or qtd is not None):
                raise ValueError("Entrada inválida apresentada com quantidade válida.")
            if not total and qtd != 0:
                raise ValueError("Quantidade mensal sem entrada.")
            ids = set()
            datas = []
            for e in entradas:
                id_ = inteiro(e["movimento_id"])
                d = data_iso(e["data_entrada"])
                if id_ == 0 or id_ in ids or d > limite or (d >= esperado) != bool(total):
                    raise ValueError("Registro de origem duplicado ou fora do período.")
                ids.add(id_)
                datas.append(d)
                if material["grupo"] == "180":
                    if not e.get("ordem_producao_id") or e.get("recebimento_id") is not None:
                        raise ValueError("Entrada de PI sem produção vinculada.")
                elif (not e.get("recebimento_id") or e.get("ordem_producao_id") is not None
                      or (fornecedor is not None and e.get("fornecedor_id") != fornecedor)):
                    raise ValueError("Origem de compra incompatível.")
                if situacao in ("disponivel","estimado"):
                    if decimal_banco(e["quantidade"]) <= 0:
                        raise ValueError("Quantidade de origem inválida.")
                    decimal_banco(e["custo_unitario"])
            if mes["ultima_data_entrada"] != (max(datas).isoformat() if datas else None):
                raise ValueError("Data de origem inconsistente.")
            anterior, sit_anterior = custo, situacao
        p0 = decimal_banco(meses[0]["custo_unitario"], opcional=True)
        p1 = decimal_banco(meses[-1]["custo_unitario"], opcional=True)
        vp = decimal_banco(material["variacao_periodo_percentual"], opcional=True, nao_negativo=False)
        if (vp is not None) != (len(meses)>1 and p0 is not None and p0>0 and p1 is not None):
            raise ValueError("Variação do período incompatível.")
    return r


def consultar_historico_materiais(cliente, grupo, inicio, fim, fornecedor=None):
    lista_meses(inicio, fim)
    dados = cliente.rpc("consultar_evolucao_custos_materiais", {
        "p_grupo":grupo,"p_mes_inicio":inicio.isoformat(),"p_mes_fim":fim.isoformat(),
        "p_fornecedor_id":fornecedor,
    }).execute().data
    return validar_historico_materiais(dados,grupo,inicio,fim,fornecedor)


def comparacao_material(m):
    a,b = m["meses"][0],m["meses"][-1]
    v = decimal_banco(m["variacao_periodo_percentual"],opcional=True,nao_negativo=False)
    estimada = a["situacao"]=="estimado" or b["situacao"]=="estimado"
    return v, estimada, a["mes_parcial"] or b["mes_parcial"]


def classificar_materiais(materiais, ordem, incluir_estimadas):
    """Ranking percentual somente com extremos comparáveis. Sem salto de lacunas
    para a variação MENSAL; aqui a comparação explícita é início x fim."""
    comparaveis, restantes = [], []
    for m in materiais:
        v,estimada,_ = comparacao_material(m)
        if v is None or (estimada and not incluir_estimadas):
            restantes.append(m)
        else:
            comparaveis.append(m)
    if ordem=="Código":
        return sorted(materiais,key=lambda m:m["codigo"])
    return sorted(comparaveis,key=lambda m:(
        -comparacao_material(m)[0] if ordem=="Maiores aumentos" else comparacao_material(m)[0],
        m["codigo"])) + sorted(restantes,key=lambda m:m["codigo"])


def tabela_ranking_materiais(materiais, incluir_estimadas=True):
    linhas=[]
    for m in materiais:
        a,b=m["meses"][0],m["meses"][-1]
        v,estimada,parcial=comparacao_material(m)
        situacao=("Sem comparação" if v is None else
                  "Comparação estimada" if estimada else "Custos observados")
        if parcial:
            situacao += " · mês parcial"
        linhas.append({
            "Código":m["codigo"],"Material":m["descricao"],"Grupo":GRUPOS.get(m["grupo"],m["grupo"]),
            "Unidade":m["unidade"],"Custo inicial":brl(a["custo_unitario"]),
            "Custo final":brl(b["custo_unitario"]),
            "Variação do período":percentual_br(v) if incluir_estimadas or not estimada else "—",
            "Comparação":situacao,"Cadastro":"Ativo" if m["ativo"] is True else "Inativo",
        })
    return linhas


def tabela_mensal_material(meses):
    return [{
        "Mês":mes_br(m["mes"])+(" (parcial)" if m["mes_parcial"] else ""),
        "Custo unitário":brl(m["custo_unitario"]),
        "Variação mensal":percentual_br(m["variacao_percentual"])+(
            " (estimada)" if m["variacao_estimada"] else ""),
        "Origem":ORIGENS_HIST.get(m["origem"],"—"),
        "Entradas":m["total_entradas_mes"],"Quantidade":numero_br(m["quantidade_entrada_mes"]),
        "Última entrada":data_dia_br(m["ultima_data_entrada"]),
        "Situação":SITUACOES_ITEM_HIST[m["situacao"]],
    } for m in meses]


def graficos_material(meses, unidade):
    pontos=[]
    segmento=0
    anterior=False
    dominio=[mes_br(m["mes"]) for m in meses]
    for m in meses:
        valor=m["custo_unitario"]
        if valor is None:
            anterior=False
            continue
        if not anterior:
            segmento+=1
        anterior=True
        pontos.append({
            "mes":mes_br(m["mes"]),"segmento":str(segmento),
            "custo":float(decimal_banco(valor)),"custo_br":brl(valor),
            "variacao":None if m["variacao_percentual"] is None else float(
                decimal_banco(m["variacao_percentual"],nao_negativo=False)),
            "variacao_br":percentual_br(m["variacao_percentual"])+(
                " (estimada)" if m["variacao_estimada"] else ""),
            "origem":ORIGENS_HIST.get(m["origem"],"—"),
            "marcador":("Mês parcial" if m["mes_parcial"] else
                        "Estimado" if m["situacao"]=="estimado" else "Observado")
        })
    if not pontos:
        return None,None
    x={"field":"mes","type":"ordinal","sort":dominio,"scale":{"domain":dominio},
       "axis":{"labelAngle":-45 if len(dominio)>8 else 0},"title":"Mês"}
    tooltip=[{"field":f,"type":"nominal","title":t} for f,t in [
        ("mes","Mês"),("custo_br",f"Custo por {unidade}"),
        ("variacao_br","Variação mensal"),("origem","Origem"),("marcador","Período")]]
    linha={"height":280,"data":{"values":pontos},
           "encoding":{"x":x,"y":{"field":"custo","type":"quantitative",
                    "title":f"Custo por {unidade} (R$)","scale":{"zero":False}},
                    "tooltip":tooltip},
           "layer":[{"mark":{"type":"line","color":"#2563eb"},
                     "encoding":{"detail":{"field":"segmento","type":"nominal"}}},
                    {"mark":{"type":"point","filled":True,"size":70},
                     "encoding":{"color":{"field":"marcador","type":"nominal",
                         "scale":{"domain":["Observado","Estimado","Mês parcial"],
                                  "range":["#2563eb","#d97706","#64748b"]}}}}]}
    vars_=[p for p in pontos if p["variacao"] is not None]
    barras=None if not vars_ else {
        "height":200,"data":{"values":vars_},"mark":"bar",
        "encoding":{"x":x,"y":{"field":"variacao","type":"quantitative","title":"Variação mensal (%)"},
          "color":{"condition":[{"test":"datum.variacao > 0","value":"#b91c1c"},
                                {"test":"datum.variacao < 0","value":"#15803d"}],"value":"#64748b"},
          "tooltip":tooltip}}
    return linha,barras


def safe_num(valor, monetario=False):
    try:
        return brl(valor) if monetario else numero_br(valor)
    except (ValueError,ArithmeticError):
        return "Inválido"


def tabela_entradas_material(mes, fornecedores):
    return [{
        "Movimentação":e["movimento_id"],"Data":data_dia_br(e["data_entrada"]),
        "Recebimento":e.get("recebimento_id") or "—","Documento":e.get("documento") or "—",
        "Fornecedor":fornecedores.get(e.get("fornecedor_id"),
            f"Fornecedor #{e['fornecedor_id']}" if e.get("fornecedor_id") is not None else "—"),
        "OP":e.get("ordem_producao_id") or "—",
        "Quantidade":safe_num(e["quantidade"]),"Custo unitário":safe_num(e["custo_unitario"],True),
    } for e in mes["entradas_consideradas"]]


def area_materiais(cliente):
    st.subheader("Evolução dos materiais")
    hoje=datetime.now(ZoneInfo("America/Sao_Paulo")).date().replace(day=1)
    opcoes=[]
    cursor=date(2000,1,1)
    while cursor<=hoje:
        opcoes.append(cursor)
        cursor=mes_seguinte(cursor)
    a,b,c=st.columns([1,1,2])
    inicio=a.selectbox("Mês inicial",opcoes,index=max(0,len(opcoes)-2),format_func=mes_br,key="mat_hist_inicio")
    fim=b.selectbox("Mês final",opcoes,index=len(opcoes)-1,format_func=mes_br,key="mat_hist_fim")
    grupo=c.selectbox("Grupo",list(GRUPOS_HIST_MAT),format_func=GRUPOS_HIST_MAT.get,key="mat_hist_grupo")
    st.button("Atualizar consulta",key="mat_hist_atualizar")
    try:
        lista_meses(inicio,fim)
        r=consultar_historico_materiais(cliente,grupo,inicio,fim)
        fornecedores={f["id"]:f["nome"] for f in r["fornecedores"]}
        if grupo in ("010","020"):
            chave=f"mat_hist_fornecedor_{grupo}"
            escolhas=[None]+list(fornecedores)
            if st.session_state.get(chave) not in escolhas:
                st.session_state.pop(chave,None)
            fornecedor=st.selectbox("Fornecedor",escolhas,key=chave,
                format_func=lambda f: "Todos" if f is None else fornecedores[f])
            if fornecedor is not None:
                r=consultar_historico_materiais(cliente,grupo,inicio,fim,fornecedor)
                st.info("Custos de aquisição deste fornecedor, inclusive a última entrada anterior dele. "
                        "Não representam o custo médio global do material.")
        st.caption("MP/ME: custo de aquisição com frete rateado. PI: custo das produções confirmadas. "
                   "Sem entrada no mês: último custo anterior (estimativa). Sem histórico: —. "
                   "O período atual é parcial; o histórico pode mudar com lançamentos retroativos.")
        a,b,c=st.columns([2,1,1])
        busca=a.text_input("Pesquisar código ou descrição",key="mat_hist_busca").strip().casefold()
        ordem=b.selectbox("Ordenar por",["Maiores aumentos","Maiores reduções","Código"],key="mat_hist_ordem")
        filtro=c.selectbox("Variação do período",["Todas","Aumentos","Reduções","Sem comparação"],key="mat_hist_filtro")
        incluir=st.checkbox("Incluir estimativas na comparação do período",value=False,key="mat_hist_estimativas")
        encontrados=[m for m in r["materiais"] if not busca or busca in (
            m["codigo"]+" "+str(m["descricao"])).casefold()]
        def atende(m):
            v,estimada,_=comparacao_material(m)
            comparavel=v is not None and (incluir or not estimada)
            return (filtro=="Todas" or (filtro=="Sem comparação" and not comparavel)
                    or (comparavel and ((filtro=="Aumentos" and v>0) or
                                        (filtro=="Reduções" and v<0))))
        encontrados=[m for m in encontrados if atende(m)]
        if not encontrados:
            st.info("Nenhum material encontrado para o filtro.")
            return
        ordenados=classificar_materiais(encontrados,ordem,incluir)
        elegiveis=[comparacao_material(m)[0] for m in ordenados if
            comparacao_material(m)[0] is not None and (incluir or not comparacao_material(m)[1])]
        a,b,c=st.columns(3)
        a.metric("Materiais encontrados",len(ordenados))
        b.metric("Com aumento no período",sum(v>0 for v in elegiveis))
        c.metric("Com redução no período",sum(v<0 for v in elegiveis))
        st.dataframe(tabela_ranking_materiais(ordenados,incluir),width="stretch",hide_index=True)
        st.caption("Comparação entre o mês inicial e final; não soma porcentagens de meses. "
                   "Não é um índice de inflação nem mede impacto financeiro sem a quantidade consumida.")
        cats={m["codigo"]:m for m in encontrados}
        chave=f"mat_hist_detalhe_{grupo}"
        if st.session_state.get(chave) not in cats:
            st.session_state.pop(chave,None)
        codigo=st.selectbox("Detalhar material",[m["codigo"] for m in ordenados],key=chave,
            format_func=lambda c:f"{c} — {cats[c]['descricao']} ({cats[c]['unidade']})")
        m=cats[codigo]
        st.subheader(m["descricao"])
        st.dataframe(tabela_mensal_material(m["meses"]),width="stretch",hide_index=True)
        linha,barras=graficos_material(m["meses"],m["unidade"])
        if linha is None:
            st.info("Sem histórico de custo para o material nesse período.")
        else:
            st.vega_lite_chart(spec=linha,use_container_width=True)
            if barras:
                st.vega_lite_chart(spec=barras,use_container_width=True)
            else:
                st.info("Sem dois meses consecutivos comparáveis.")
        por_mes={x["mes"]:x for x in m["meses"]}
        mes=st.selectbox("Rastrear entradas do mês",list(por_mes),index=len(por_mes)-1,
            format_func=mes_br,key=f"mat_hist_registros_{codigo}_{inicio}_{fim}")
        escolhido=por_mes[mes]
        if escolhido["entradas_consideradas"]:
            st.caption("Registros utilizados na média ou na estimativa, incluindo entradas inválidas se houver.")
            st.dataframe(tabela_entradas_material(escolhido,fornecedores),width="stretch",hide_index=True)
        else:
            st.info("Nenhuma entrada anterior ou do mês disponível.")
    except Exception as exc:
        print(f"Histórico de materiais: {type(exc).__name__}: {exc}",flush=True)
        st.error("Não foi possível consultar a evolução dos materiais. Confira o banco e tente novamente.")


def decompor_impacto_pa(mes_inicial, mes_final):
    """Análise gerencial sobre o retorno já validado, por unidade de PA.
    Ordem da decomposição: preço primeiro, quantidade depois. Não grava custo.
    Para adição/remoção, todo o efeito pertence à formulação."""
    if not mes_inicial["itens"] or not mes_final["itens"]:
        return None
    base0=decimal_banco(mes_inicial["quantidade_base"])
    base1=decimal_banco(mes_final["quantidade_base"])
    if base0<=0 or base1<=0:
        return None
    antigos={i["material_codigo"]:i for i in mes_inicial["itens"]}
    novos={i["material_codigo"]:i for i in mes_final["itens"]}
    linhas=[]
    with localcontext() as ctx:
        ctx.prec=50
        for codigo in sorted(antigos.keys() | novos.keys()):
            a,b=antigos.get(codigo),novos.get(codigo)
            q0=decimal_banco(a["quantidade"])/base0 if a else Decimal(0)
            q1=decimal_banco(b["quantidade"])/base1 if b else Decimal(0)
            p0=decimal_banco(a["custo_unitario"],opcional=True) if a else None
            p1=decimal_banco(b["custo_unitario"],opcional=True) if b else None
            preco=formulacao=None
            motivo=("Incluído" if not a else "Removido" if not b else
                    "Consumo alterado" if a["tipo_consumo"]!=b["tipo_consumo"] else "Comum")
            estimado=any(i and i["situacao"]=="estimado" for i in (a,b))
            if a and b and (a.get("unidade")!=b.get("unidade") or a.get("grupo")!=b.get("grupo")):
                motivo="Cadastro incompatível"
            elif a and b and p0 is not None and p1 is not None:
                preco=q0*(p1-p0)
                formulacao=(q1-q0)*p1
            elif not a and p1 is not None:
                preco,formulacao=Decimal(0),q1*p1
            elif not b and p0 is not None:
                preco,formulacao=Decimal(0),-q0*p0
            total=None if preco is None or formulacao is None else preco+formulacao
            linhas.append({
                "codigo":codigo,"componente":(b or a)["componente"],
                "unidade":(b or a)["unidade"],"q0":q0,"q1":q1,"p0":p0,"p1":p1,
                "preco":preco,"formulacao":formulacao,"total":total,
                "motivo":motivo,"estimado":estimado,
            })
        conhecidos=[i for i in linhas if i["total"] is not None]
        completo=(len(conhecidos)==len(linhas)
                  and mes_inicial["custo_unitario_pa"] is not None
                  and mes_final["custo_unitario_pa"] is not None)
        return {"linhas":sorted(linhas,key=lambda i:(i["total"] is None,
                    -i["total"] if i["total"] is not None else Decimal(0),i["codigo"])),
                "completo":completo,"estimado":any(i["estimado"] for i in linhas),
                "preco":sum((i["preco"] for i in conhecidos),Decimal(0)) if completo else None,
                "formulacao":sum((i["formulacao"] for i in conhecidos),Decimal(0)) if completo else None,
                "total":sum((i["total"] for i in conhecidos),Decimal(0)) if completo else None}


def mostrar_impactos_pa(r):
    st.subheader("Impacto por componente")
    if len(r["meses"])<2:
        st.info("Selecione pelo menos dois meses para investigar a variação.")
        return
    # A comparação dos extremos é explícita; não mistura a soma de variações mensais.
    m0,m1=r["meses"][0],r["meses"][-1]
    st.caption(f"{mes_br(m0['mes'])} × {mes_br(m1['mes'])} · por {r['unidade_pa']} de PA")
    if m0["mes_parcial"] or m1["mes_parcial"]:
        st.warning("A comparação inclui um mês parcial.")
    impacto=decompor_impacto_pa(m0,m1)
    if impacto is None:
        st.info("Não há formulação comparável nos dois extremos. Altere o período ou consulte a ficha atual.")
        return
    a,b,c=st.columns(3)
    a.metric("Efeito dos preços",brl(impacto["preco"]))
    b.metric("Efeito da formulação",brl(impacto["formulacao"]))
    c.metric("Variação total por unidade",brl(impacto["total"]))
    if not impacto["completo"]:
        st.warning("Comparação incompleta. Os impactos conhecidos por componente não explicam "
                   "a variação total do produto; os totais ficam indisponíveis.")
    if impacto["estimado"]:
        st.warning("Há custos ou consumos estimados nos meses comparados.")
    linhas=[{"Código":i["codigo"],"Componente":i["componente"],"Unidade":i["unidade"],
        "Qtd. inicial/PA":numero_br(i["q0"],6),"Qtd. final/PA":numero_br(i["q1"],6),
        "Preço inicial":brl(i["p0"]),"Preço final":brl(i["p1"]),
        "Efeito preço":brl(i["preco"]),"Efeito formulação":brl(i["formulacao"]),
        "Impacto por PA":brl(i["total"]),
        "Situação":("Sem comparação · " if i["total"] is None else "")+i["motivo"]+
                   (" · Estimado" if i["estimado"] else "")} for i in impacto["linhas"]]
    st.dataframe(linhas,width="stretch",hide_index=True)
    pontos=[{"material":f"{i['codigo']} — {i['componente']}","impacto":float(i["total"]),
              "valor":brl(i["total"])} for i in impacto["linhas"] if i["total"] is not None]
    if pontos:
        st.vega_lite_chart(spec={
            "height":max(160,28*len(pontos)),"data":{"values":pontos},"mark":"bar",
            "encoding":{"y":{"field":"material","type":"nominal","sort":[p["material"] for p in pontos],"title":None},
                "x":{"field":"impacto","type":"quantitative","title":f"Impacto por {r['unidade_pa']} (R$)"},
                "color":{"condition":[{"test":"datum.impacto > 0","value":"#b91c1c"},
                    {"test":"datum.impacto < 0","value":"#15803d"}],"value":"#64748b"},
                "tooltip":[{"field":"material","type":"nominal"},{"field":"valor","type":"nominal","title":"Impacto"}]}},
            use_container_width=True)
    st.caption("Efeito preço: quantidade inicial por unidade × mudança de custo unitário. "
               "Efeito formulação: mudança de quantidade por unidade × custo final. "
               "Inclusões e exclusões são atribuídas à formulação. Cálculo analítico a partir dos custos "
               "retornados pelo banco; arredondamento somente na exibição. "
               "Não representa impacto de vendas nem consumo efetivo.")


def main():
    st.title("💰 Custos e evolução de preços")
    try:
        cliente = conectar_supabase()
        user = cliente.auth.get_user().user
        if user is None:
            st.error("Entre no sistema para consultar custos de produtos.")
            return
        if cliente.rpc("eh_administrador").execute().data is not True:
            st.warning("A consulta de custos é restrita aos administradores.")
            return
    except Exception as exc:
        print(f"Catálogo de custos: {type(exc).__name__}: {exc}", flush=True)
        st.error("Não foi possível consultar os produtos e permissões. Confira os logs e tente novamente.")
        return

    area = st.radio("Área", ["Custo atual", "Evolução de custos", "Evolução dos materiais"],
                    horizontal=True, label_visibility="collapsed", key="cpa_area")
    if area == "Evolução dos materiais":
        area_materiais(cliente)
        return
    try:
        opcoes = carregar_opcoes(cliente, str(user.id))
    except Exception as exc:
        print(f"Catálogo de PA: {type(exc).__name__}: {exc}",flush=True)
        st.error("Não foi possível carregar as fichas vigentes.")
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
