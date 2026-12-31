"""El Patrón: apontamento comercial de vendas. Escritas somente por RPC."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

ORIGENS = {"instadelivery": "InstaDelivery", "manual": "Manual"}
CANAIS = {"delivery": "Delivery", "balcao": "Balcão", "salao": "Salão", "nao_informado": "Não informado"}
PAGAMENTOS = {"pago": "Pago", "pendente": "Pendente", "nao_informado": "Não informado"}
TIPOS = {"simples": "Simples", "meio_a_meio": "Meio a meio", "combo": "Combo", "personalizado": "Personalizado"}
COMPONENTES = {"sabor": "Sabor", "metade": "Metade", "adicional": "Adicional", "item_combo": "Item de combo"}
MAX_VALOR = Decimal("99999999.99")
PREFIXO = "vs_"


def hoje():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def decimal_br(valor, casas=2, *, minimo=Decimal("0"), maximo=MAX_VALOR):
    texto = str(valor if valor is not None else "").strip()
    if not re.fullmatch(r"[0-9]+(?:[,.][0-9]{1," + str(casas) + r"})?", texto):
        raise ValueError(f"Informe um número válido com até {casas} casas decimais, sem separador de milhares.")
    try:
        numero = Decimal(texto.replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError("Número inválido.") from exc
    if not numero.is_finite() or not minimo <= numero <= maximo:
        raise ValueError("Número fora dos limites permitidos.")
    return numero


def moeda(valor):
    return "R$ " + format(Decimal(str(valor)), ",.2f").replace(",", "_").replace(".", ",").replace("_", ".")


def texto_decimal(valor, casas=2):
    return format(Decimal(str(valor)), f".{casas}f").replace(".", ",")


def numero_json(valor):
    """Valores JSON numéricos; preserva a precisão decimal esperada na RPC."""
    if valor == valor.to_integral_value():
        return int(valor)
    n = float(valor)
    if Decimal(str(n)) != valor:
        raise ValueError("Número fora da precisão admitida pela API.")
    return n


def inteiro(valor, minimo=1, maximo=10000):
    if isinstance(valor, bool) or not re.fullmatch(r"[0-9]+", str(valor)):
        raise ValueError("Quantidade deve ser inteira.")
    n = int(valor)
    if not minimo <= n <= maximo:
        raise ValueError(f"Quantidade deve estar entre {minimo} e {maximo}.")
    return n


def texto_obrigatorio(valor, limite, nome):
    texto = str(valor or "").strip()
    if not 1 <= len(texto) <= limite:
        raise ValueError(f"{nome}: informe de 1 a {limite} caracteres.")
    return texto


def validar_item(item, indice=1):
    tipo = item.get("tipo")
    if tipo not in TIPOS:
        raise ValueError(f"Item {indice}: tipo inválido.")
    descricao = texto_obrigatorio(item.get("descricao"), 250, f"Item {indice}")
    qtd = inteiro(item.get("quantidade"))
    valor = decimal_br(item.get("valor_total_item"))
    componentes = item.get("componentes", [])
    if not isinstance(componentes, list) or len(componentes) > 100:
        raise ValueError(f"Item {indice}: lista de componentes inválida.")
    comps = []
    metades = 0
    for c in componentes:
        tc = c.get("tipo")
        if tc not in COMPONENTES:
            raise ValueError(f"Item {indice}: tipo de componente inválido.")
        q = decimal_br(c.get("quantidade_por_unidade"), 6, minimo=Decimal("0.000001"), maximo=Decimal("10000"))
        if tc == "metade":
            metades += 1
            if q != Decimal("0.5"):
                raise ValueError(f"Item {indice}: cada metade deve corresponder a 0,5.")
        comps.append({
            "descricao": texto_obrigatorio(c.get("descricao"), 250, f"Componente do item {indice}"),
            "tipo": tc, "quantidade_por_unidade": numero_json(q),
            "material_codigo": c.get("material_codigo") or None,
        })
    if (tipo == "meio_a_meio" and metades != 2) or (tipo != "meio_a_meio" and metades != 0):
        raise ValueError(f"Item {indice}: meio a meio exige exatamente duas metades; os demais tipos não aceitam metades.")
    return {
        "descricao": descricao, "tipo": tipo, "quantidade": qtd,
        "valor_total_item": numero_json(valor), "material_codigo": item.get("material_codigo") or None,
        "componentes": comps,
    }, valor


def montar_payload(cabecalho, itens, substitui=None, *, hoje_ref=None):
    origem = cabecalho.get("origem")
    canal = cabecalho.get("canal")
    pgto = cabecalho.get("situacao_pagamento")
    if origem not in ORIGENS or canal not in CANAIS or pgto not in PAGAMENTOS:
        raise ValueError("Origem, canal ou situação de pagamento inválidos.")
    numero = texto_obrigatorio(cabecalho.get("numero_pedido"), 80, "Número do pedido")
    data = cabecalho.get("data_venda")
    if not isinstance(data, date) or isinstance(data, datetime) or data > (hoje_ref or hoje()):
        raise ValueError("Informe uma data de venda válida, não futura.")
    hora = str(cabecalho.get("hora_venda") or "").strip()
    if hora:
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", hora):
            raise ValueError("Hora inválida. Use HH:MM ou deixe em branco.")
        hora += ":00"
    if not 1 <= len(itens) <= 200:
        raise ValueError("Informe de 1 a 200 linhas de itens.")
    payload_itens, subtotal = [], Decimal("0")
    for i, item in enumerate(itens, 1):
        pi, valor = validar_item(item, i)
        payload_itens.append(pi)
        subtotal += valor
    if subtotal > MAX_VALOR:
        raise ValueError("Subtotal excede o limite permitido.")
    taxa = decimal_br(cabecalho.get("taxa_entrega"))
    desconto = decimal_br(cabecalho.get("desconto"))
    acrescimo = decimal_br(cabecalho.get("acrescimo"))
    total = decimal_br(cabecalho.get("valor_total"))
    calculado = subtotal + taxa - desconto + acrescimo
    if total != calculado:
        raise ValueError(f"Total divergente: calculado {moeda(calculado)}, informado {moeda(total)}.")
    return {
        "p_origem": origem, "p_numero_pedido": numero, "p_data_venda": data.isoformat(),
        "p_hora_venda": hora or None, "p_canal": canal, "p_situacao_pagamento": pgto,
        "p_taxa_entrega": numero_json(taxa), "p_desconto": numero_json(desconto),
        "p_acrescimo": numero_json(acrescimo), "p_valor_total": numero_json(total),
        "p_itens": payload_itens, "p_substitui_venda_id": substitui,
    }


def novo_rascunho():
    return {"epoch": uuid4().hex, "substitui": None, "itens": [], "cabecalho": {
        "origem": "instadelivery", "numero_pedido": "", "data_venda": hoje(),
        "hora_venda": "", "canal": "nao_informado", "situacao_pagamento": "nao_informado",
        "taxa_entrega": "0,00", "desconto": "0,00", "acrescimo": "0,00", "valor_total": "",
    }}


def id_rpc(data):
    if isinstance(data, bool):
        raise ValueError("Identificador inesperado.")
    try:
        return inteiro(data, 1, 9223372036854775807)
    except ValueError as exc:
        raise ValueError("Resposta não confirmou o lançamento; consulte o histórico.") from exc


def erro_seguro(exc):
    msg = getattr(exc, "message", None)
    if isinstance(exc, ValueError):
        return str(exc)
    # O servidor pode devolver erros de negócio; não mostramos cabeçalhos/credenciais.
    return str(msg) if msg else "Não foi possível concluir. Confira a conexão e consulte o histórico antes de repetir a operação."


def paginar(criar_consulta, tamanho=200):
    dados, inicio = [], 0
    while True:
        lote = criar_consulta().range(inicio, inicio+tamanho-1).execute().data or []
        if not isinstance(lote, list):
            raise ValueError("Resposta de consulta inesperada.")
        dados.extend(lote)
        if len(lote) < tamanho:
            return dados
        inicio += len(lote)


def carregar_catalogo(cliente):
    mats = paginar(lambda: cliente.table("materiais").select("codigo,descricao,grupo,ativo").eq("ativo", True).order("codigo"))
    return {str(m["codigo"]): m for m in mats}


def carregar_detalhes(cliente, venda_id):
    itens = paginar(lambda: cliente.table("vendas_manuais_itens").select("*").eq("venda_id", venda_id).order("sequencia"))
    for item in itens:
        item["componentes"] = paginar(lambda: cliente.table("vendas_manuais_componentes").select("*").eq("item_id", item["id"]).order("sequencia"))
    return itens


def rascunho_correcao(venda, itens):
    draft = novo_rascunho()
    draft["substitui"] = int(venda["id"])
    c = draft["cabecalho"]
    for campo in ("origem", "numero_pedido", "canal", "situacao_pagamento"):
        c[campo] = venda[campo]
    c["data_venda"] = date.fromisoformat(str(venda["data_venda"]))
    c["hora_venda"] = str(venda.get("hora_venda") or "")[:5]
    for campo in ("taxa_entrega", "desconto", "acrescimo", "valor_total"):
        c[campo] = texto_decimal(venda[campo])
    for item in itens:
        draft["itens"].append({
            "_id": uuid4().hex, "descricao": item["descricao"], "tipo": item["tipo"],
            "quantidade": int(item["quantidade"]), "material_codigo": item.get("material_codigo"),
            "valor_total_item": texto_decimal(item["valor_total_item"]),
            "componentes": [{
                "_id": uuid4().hex, "descricao": comp["descricao"], "tipo": comp["tipo"],
                "quantidade_por_unidade": format(Decimal(str(comp["quantidade_por_unidade"])), "f").replace(".", ","),
                "material_codigo": comp.get("material_codigo"),
            } for comp in item["componentes"]],
        })
    return draft


def seletor(st, label, opcoes, atual, chave, **kwargs):
    return st.selectbox(label, list(opcoes), index=list(opcoes).index(atual), format_func=opcoes.get, key=chave, **kwargs)


def codigo_widget(st, catalogo, chave, atual=None):
    atual = str(atual) if atual else None
    codigos = [None] + list(catalogo)
    if atual and atual not in catalogo:
        codigos.append(atual)
    def rotulo(codigo):
        if codigo is None:
            return "Sem associação (pendente)"
        m = catalogo.get(codigo)
        return f"{codigo} — {m['descricao']} ({m['grupo']})" if m else f"{codigo} — fora do catálogo ativo (histórico)"
    return st.selectbox("Código no cadastro (opcional)", codigos, index=codigos.index(atual), format_func=rotulo, key=chave)


def render_cabecalho(st, draft):
    c = draft["cabecalho"]
    p = "vs_head_" + draft["epoch"]
    a, b, d = st.columns(3)
    with a:
        origem = seletor(st, "Origem", ORIGENS, c["origem"], p+"_origem", disabled=draft["substitui"] is not None)
        numero = st.text_input("Número do pedido", value=c["numero_pedido"], max_chars=80, key=p+"_numero", disabled=draft["substitui"] is not None)
    with b:
        data = st.date_input("Data da venda", value=c["data_venda"], max_value=hoje(), format="DD/MM/YYYY", key=p+"_data")
        hora = st.text_input("Hora (HH:MM, opcional)", value=c["hora_venda"], max_chars=5, key=p+"_hora")
    with d:
        canal = seletor(st, "Canal", CANAIS, c["canal"], p+"_canal")
        pgto = seletor(st, "Situação de pagamento", PAGAMENTOS, c["situacao_pagamento"], p+"_pgto")
    c.update(origem=origem, numero_pedido=numero, data_venda=data, hora_venda=hora, canal=canal, situacao_pagamento=pgto)


def render_form_item(st, catalogo, draft, item=None):
    p = "vs_item_" + draft["epoch"] + (item["_id"] if item else "_novo_" + str(draft.get("_add_rev", 0)))
    atual = item or {"descricao": "", "tipo": "simples", "quantidade": 1, "valor_total_item": "", "material_codigo": None}
    with st.form(p):
        descricao = st.text_input("Descrição conforme o pedido", value=atual["descricao"], max_chars=250, key=p+"_descricao")
        a, b, c = st.columns(3)
        with a:
            tipo = seletor(st, "Tipo", TIPOS, atual["tipo"], p+"_tipo")
        with b:
            quantidade = st.number_input("Quantidade", min_value=1, max_value=10000, value=int(atual["quantidade"]), step=1, key=p+"_qtd")
        with c:
            valor = st.text_input("Valor total da linha (R$)", value=atual["valor_total_item"], key=p+"_valor")
        codigo = codigo_widget(st, catalogo, p+"_codigo", atual.get("material_codigo"))
        enviar = st.form_submit_button("Salvar alterações" if item else "Adicionar item", type="primary")
    if enviar:
        try:
            descricao = texto_obrigatorio(descricao, 250, "Descrição")
            v = decimal_br(valor)
            dados = {"descricao": descricao, "tipo": tipo, "quantidade": inteiro(quantidade),
                     "valor_total_item": texto_decimal(v), "material_codigo": codigo}
            if item:
                item.update(dados)
            else:
                if len(draft["itens"]) >= 200:
                    raise ValueError("Limite de 200 itens atingido.")
                draft["itens"].append({"_id": uuid4().hex, **dados, "componentes": []})
                draft["_add_rev"] = draft.get("_add_rev", 0) + 1
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


def render_componentes(st, draft, item, catalogo):
    p = "vs_comp_" + draft["epoch"] + item["_id"] + "_" + str(item.get("_component_rev", 0))
    st.caption("Componentes são escolhas comerciais por unidade do item. Não somam preço nem movimentam estoque.")
    if item["tipo"] == "meio_a_meio":
        st.caption("Inclua duas metades de 0,5 cada. Adicionais são registrados separadamente.")
    for co in item["componentes"]:
        a, b = st.columns([5, 1])
        a.write(f"{COMPONENTES[co['tipo']]}: {co['descricao']} · {co['quantidade_por_unidade']}")
        if b.button("Remover", key=p+"_rm_"+co["_id"]):
            item["componentes"].remove(co)
            st.rerun()
    tipos = dict(COMPONENTES)
    if item["tipo"] != "meio_a_meio":
        tipos.pop("metade")
    with st.form(p+"_add"):
        a, b = st.columns(2)
        with a:
            tipo = seletor(st, "Tipo de componente", tipos, "metade" if "metade" in tipos else "sabor", p+"_tipo")
        with b:
            quantidade = st.text_input("Quantidade por unidade", value="0,5" if "metade" in tipos else "1", key=p+"_qtd")
        descricao = st.text_input("Descrição do componente", max_chars=250, key=p+"_descricao")
        codigo = codigo_widget(st, catalogo, p+"_codigo")
        enviar = st.form_submit_button("Adicionar componente")
    if enviar:
        try:
            if len(item["componentes"]) >= 100:
                raise ValueError("Limite de componentes atingido.")
            q = decimal_br(quantidade, 6, minimo=Decimal("0.000001"), maximo=Decimal("10000"))
            if tipo == "metade":
                if q != Decimal("0.5") or sum(c["tipo"] == "metade" for c in item["componentes"]) >= 2:
                    raise ValueError("São permitidas exatamente duas metades de 0,5.")
            item["componentes"].append({"_id": uuid4().hex, "descricao": texto_obrigatorio(descricao, 250, "Componente"),
                "tipo": tipo, "quantidade_por_unidade": format(q, "f").replace(".", ","), "material_codigo": codigo})
            item["_component_rev"] = item.get("_component_rev", 0) + 1
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


def render_lancamento(st, cliente, catalogo, draft):
    if draft["substitui"] is not None:
        st.info(f"Correção vinculada à venda cancelada #{draft['substitui']}.")
    st.subheader("Dados do pedido")
    render_cabecalho(st, draft)
    st.subheader("Itens")
    st.caption("Informe o valor total de cada linha, não o valor unitário. Ex.: 2 × R$ 63 = R$ 126,00.")
    with st.expander("Adicionar item", expanded=True):
        render_form_item(st, catalogo, draft)
    for i, item in enumerate(draft["itens"], 1):
        titulo = f"{i}. {item['descricao']} · {item['quantidade']} un · {moeda(decimal_br(item['valor_total_item']))}"
        with st.expander(titulo):
            # Formulário separado permite editar sem perder os componentes.
            render_form_item(st, catalogo, draft, item)
            render_componentes(st, draft, item, catalogo)
            if st.button("Remover item e componentes", key="vs_rm_"+item["_id"]):
                draft["itens"].remove(item)
                st.rerun()
    if not draft["itens"]:
        st.info("Adicione pelo menos um item para lançar o pedido.")
    st.subheader("Conferência financeira")
    subtotal = sum((decimal_br(i["valor_total_item"]) for i in draft["itens"]), Decimal("0"))
    p = "vs_total_" + draft["epoch"]
    c = draft["cabecalho"]
    a, b, d, e = st.columns(4)
    c["taxa_entrega"] = a.text_input("Taxa de entrega (R$)", value=c["taxa_entrega"], key=p+"_taxa")
    c["desconto"] = b.text_input("Desconto (R$)", value=c["desconto"], key=p+"_desc")
    c["acrescimo"] = d.text_input("Acréscimo (R$)", value=c["acrescimo"], key=p+"_acr")
    c["valor_total"] = e.text_input("Total do comprovante (R$)", value=c["valor_total"], key=p+"_total")
    a, b = st.columns(2)
    a.metric("Subtotal dos itens", moeda(subtotal))
    try:
        total = subtotal + decimal_br(c["taxa_entrega"]) - decimal_br(c["desconto"]) + decimal_br(c["acrescimo"])
        b.metric("Total calculado", moeda(total))
        try:
            informado = decimal_br(c["valor_total"])
            if informado != total:
                st.warning(f"Divergência de {moeda(abs(informado-total))}. Confira o pedido.")
        except ValueError:
            pass
    except ValueError:
        b.metric("Total calculado", "—")
    if st.button("Registrar venda", type="primary", key=p+"_registrar"):
        try:
            payload = montar_payload(c, draft["itens"], draft["substitui"])
            venda_id = id_rpc(cliente.rpc("lancar_venda_manual", payload).execute().data)
        except Exception as exc:
            st.error(erro_seguro(exc))
            st.caption("O rascunho foi preservado. Se houve falha de conexão, confira o histórico antes de tentar novamente.")
        else:
            st.session_state["vs_draft"] = novo_rascunho()
            st.session_state["vs_flash"] = f"Venda #{venda_id} registrada com sucesso."
            st.rerun()
    limpar = st.checkbox("Confirmo que desejo descartar o rascunho atual", key=p+"_confirmar_limpeza")
    if st.button("Limpar rascunho", disabled=not limpar, key=p+"_limpar"):
        st.session_state["vs_draft"] = novo_rascunho()
        st.rerun()


def render_historico(st, cliente, uid, draft):
    st.subheader("Consulta de vendas")
    a, b, c = st.columns(3)
    inicio = a.date_input("De", value=hoje().replace(day=1), format="DD/MM/YYYY", key="vs_h_inicio")
    fim = b.date_input("Até", value=hoje(), format="DD/MM/YYYY", key="vs_h_fim")
    status = c.selectbox("Status", ["Todas", "Lançadas", "Canceladas"], key="vs_h_status")
    numero = st.text_input("Número do pedido (opcional, exato)", key="vs_h_numero").strip()
    if inicio > fim:
        st.warning("Período inválido.")
        return
    def consulta():
        q = cliente.table("vendas_manuais").select("*").eq("usuario_id", uid).gte("data_venda", inicio.isoformat()).lte("data_venda", fim.isoformat())
        if status != "Todas":
            q = q.eq("status", "lancada" if status == "Lançadas" else "cancelada")
        if numero:
            q = q.eq("numero_pedido", numero)
        return q.order("data_venda", desc=True).order("id", desc=True)
    vendas = paginar(consulta)
    if not vendas:
        st.info("Nenhuma venda encontrada no período.")
        return
    vigentes = [v for v in vendas if v["status"] == "lancada"]
    st.metric("Total lançado no filtro (inclui pendentes)", moeda(sum((Decimal(str(v["valor_total"])) for v in vigentes), Decimal("0"))))
    st.dataframe([{
        "ID": v["id"], "Pedido": v["numero_pedido"], "Data": date.fromisoformat(v["data_venda"]).strftime("%d/%m/%Y"),
        "Origem": ORIGENS.get(v["origem"], v["origem"]), "Canal": CANAIS.get(v["canal"], v["canal"]), 
        "Pagamento": PAGAMENTOS.get(v["situacao_pagamento"], v["situacao_pagamento"]),
        "Total": moeda(v["valor_total"]), "Status": v["status"], "Substitui": v.get("substitui_venda_id"),
    } for v in vendas], hide_index=True, use_container_width=True)
    mapa = {int(v["id"]): v for v in vendas}
    id_venda = st.selectbox("Abrir venda", list(mapa), format_func=lambda n: f"#{n} — {mapa[n]['numero_pedido']} · {moeda(mapa[n]['valor_total'])}", key="vs_h_venda")
    venda = mapa[id_venda]
    itens = carregar_detalhes(cliente, id_venda)
    st.write(f"Itens: {moeda(venda['valor_itens'])} | Taxa: {moeda(venda['taxa_entrega'])} | Desconto: {moeda(venda['desconto'])} | Acréscimo: {moeda(venda['acrescimo'])}")
    for item in itens:
        with st.expander(f"{item['sequencia']}. {item['descricao']} · {item['quantidade']} un · {moeda(item['valor_total_item'])}"):
            st.write(f"Tipo: {TIPOS[item['tipo']]} | Código: {item.get('material_codigo') or 'Pendente'}")
            for co in item["componentes"]:
                st.write(f"{COMPONENTES[co['tipo']]} — {co['descricao']} — {co['quantidade_por_unidade']} por unidade — {co.get('material_codigo') or 'Pendente'}")
    if venda["status"] == "lancada":
        with st.form(f"vs_cancel_{id_venda}"):
            motivo = st.text_area("Motivo do cancelamento", max_chars=500)
            confirmar = st.checkbox("Confirmo o cancelamento. O histórico será preservado.")
            enviar = st.form_submit_button("Cancelar venda")
        if enviar:
            try:
                if not confirmar:
                    raise ValueError("Confirme o cancelamento.")
                motivo = texto_obrigatorio(motivo, 500, "Motivo")
                id_rpc(cliente.rpc("cancelar_venda_manual", {"p_venda_id": id_venda, "p_motivo": motivo}).execute().data)
            except Exception as exc:
                st.error(erro_seguro(exc))
            else:
                st.session_state["vs_flash"] = f"Venda #{id_venda} cancelada."
                st.rerun()
    else:
        st.warning("Venda cancelada: " + str(venda.get("motivo_cancelamento") or "—"))
        sucessoras = cliente.table("vendas_manuais").select("id").eq("substitui_venda_id", id_venda).execute().data or []
        if sucessoras:
            st.caption("Já possui correção vinculada.")
        else:
            ocupado = bool(draft["itens"] or draft["substitui"] or draft["cabecalho"] != novo_rascunho()["cabecalho"])
            if ocupado:
                st.caption("Finalize ou limpe o rascunho atual antes de iniciar uma correção.")
            if st.button("Preparar novo lançamento de correção", disabled=ocupado, key=f"vs_corrigir_{id_venda}"):
                st.session_state["vs_draft"] = rascunho_correcao(venda, itens)
                st.session_state["vs_area_pendente"] = "Novo lançamento"
                st.rerun()


def main():
    import streamlit as st
    from database_supabase import conectar_supabase

    st.title("🧾 EL PATRÓN — Vendas")
    st.caption("Apontamento comercial manual · sem baixa de estoque ou integração financeira nesta versão.")
    try:
        cliente = conectar_supabase()
        user = cliente.auth.get_user().user
        if user is None:
            st.error("Entre no sistema para acessar as vendas.")
            st.stop()
        uid = str(user.id)
        if cliente.rpc("eh_administrador").execute().data is not True:
            st.error("Acesso restrito ao administrador.")
            st.stop()
    except Exception as exc:
        st.error("Não foi possível validar o acesso: " + erro_seguro(exc))
        st.stop()
    if st.session_state.get("vs_uid") != uid:
        for chave in list(st.session_state):
            if str(chave).startswith(PREFIXO):
                del st.session_state[chave]
        st.session_state["vs_uid"] = uid
    if "vs_draft" not in st.session_state:
        st.session_state["vs_draft"] = novo_rascunho()
    draft = st.session_state["vs_draft"]
    msg = st.session_state.pop("vs_flash", None)
    if msg:
        st.success(msg)
    pendente = st.session_state.pop("vs_area_pendente", None)
    if pendente:
        st.session_state["vs_area"] = pendente
    area = st.radio("Área", ["Novo lançamento", "Consultar / corrigir"], horizontal=True, key="vs_area", label_visibility="collapsed")
    try:
        if area == "Novo lançamento":
            catalogo = carregar_catalogo(cliente)
            render_lancamento(st, cliente, catalogo, draft)
        else:
            render_historico(st, cliente, uid, draft)
    except Exception as exc:
        st.error("Não foi possível concluir a operação: " + erro_seguro(exc))


if __name__ == "__main__":
    main()
