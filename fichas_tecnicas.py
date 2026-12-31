"""Cadastro central das fichas PI/PA. Todas as gravações passam pelas RPCs do ERP."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re
import os
from zoneinfo import ZoneInfo

import streamlit as st
from database_supabase import conectar_supabase

GRUPOS = {"180": "PI", "030": "PA"}
STATUS = {"rascunho": "Em elaboração", "ativa": "Vigente", "inativa": "Obsoleta"}
TIPOS = {
    "proporcional": "Proporcional",
    "fixo": "Fixo",
    "variavel": "Variável",
}
AREAS = ["Novo cadastro", "Consultar", "Editar / revisar", "Histórico"]
CAMPOS_FICHA = (
    "id,produto_codigo,versao,descricao,quantidade_base,rendimento_padrao,"
    "status,criado_em,usuario_id,motivo_revisao,aprovado_em,aprovado_por,"
    "inativado_em,controle_edicao"
)
CAMPOS_ITEM = "material_codigo,quantidade,ingrediente_referencia,tipo_consumo"
CAMPOS_MATERIAL = "codigo,descricao,unidade,grupo,ativo,controla_estoque"


def decimal_br(valor, *, opcional=False):
    """Aceita vírgula ou ponto decimal, sem separador de milhares."""
    texto = str(valor if valor is not None else "").strip()
    if not texto and opcional:
        return None
    if not re.fullmatch(r"[0-9]+(?:[,.][0-9]{1,6})?", texto):
        raise ValueError("Informe um valor positivo com até 6 casas decimais, sem separador de milhares.")
    try:
        d = Decimal(texto.replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError("Valor numérico inválido.") from exc
    if not d.is_finite() or d <= 0:
        raise ValueError("Informe um valor maior que zero.")
    return d


def numero_json(d):
    """RPC recebe números JSON; não envia valores Decimal como strings."""
    if d is None:
        return None
    if d == d.to_integral_value():
        return int(d)
    try:
        convertido = float(d)
        if Decimal(str(convertido)) != d:
            raise ValueError("Quantidade excede a precisão de transporte. Reduza o número de algarismos.")
        return convertido
    except (OverflowError, InvalidOperation) as exc:
        raise ValueError("Quantidade fora da precisão permitida.") from exc


def dec_banco(valor):
    d = Decimal(str(valor))
    if not d.is_finite():
        raise ValueError("O banco retornou quantidade inválida.")
    return d


def numero_br(valor, vazio="—"):
    if valor is None or valor == "":
        return vazio
    d = dec_banco(valor)
    texto = format(d, "f")
    if "." in texto:
        texto = texto.rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def data_br(valor):
    if not valor:
        return "Não registrado"
    try:
        return datetime.fromisoformat(str(valor).replace("Z", "+00:00")).astimezone(
            ZoneInfo("America/Sao_Paulo")
        ).strftime("%d/%m/%Y %H:%M")
    except (ValueError, TypeError, KeyError):
        return str(valor)


def revisao(versao):
    # A numeração interna começa em 1; a apresentação documental começa em 00.
    return f"{int(versao) - 1:02d}"


def erro_seguro(exc):
    msg = getattr(exc, "message", None)
    return str(msg) if msg else "Não foi possível concluir a operação. Confira a conexão e consulte o registro novamente."


def aprovacao_habilitada():
    """Proteção de interface durante a homologação; as RPCs continuam soberanas."""
    if os.getenv("ELPATRON_FT_HABILITAR_APROVACAO", "").strip() == "1":
        return True
    try:
        return st.secrets.get("ELPATRON_FT_HABILITAR_APROVACAO", False) is True
    except Exception:
        return False


def id_rpc(resposta):
    """Supabase/PostgREST retorna um escalar para as RPCs bigint."""
    if isinstance(resposta, bool) or resposta is None:
        raise ValueError("A resposta não contém um identificador válido.")
    if isinstance(resposta, int):
        numero = resposta
    elif isinstance(resposta, str) and resposta.isdigit():
        numero = int(resposta)
    else:
        raise ValueError("A resposta não contém um identificador válido.")
    if numero <= 0:
        raise ValueError("A resposta não contém um identificador válido.")
    return numero


def paginar(criar_consulta, tamanho=500):
    """Lê todos os registros em ordem estável, respeitando o limite da API."""
    registros = []
    inicio = 0
    while True:
        lote = criar_consulta().range(inicio, inicio + tamanho - 1).execute().data or []
        if not isinstance(lote, list):
            raise ValueError("Resposta de consulta inesperada.")
        registros.extend(lote)
        if len(lote) < tamanho:
            break
        inicio += len(lote)
    return registros


def carregar_catalogo(cliente, uid):
    mats = paginar(lambda: cliente.table("materiais").select(CAMPOS_MATERIAL).order("codigo"))
    fichas = paginar(lambda: cliente.table("fichas_tecnicas").select(CAMPOS_FICHA)
                    .eq("usuario_id", uid).order("id"))
    return {str(m["codigo"]): m for m in mats}, {int(f["id"]): f for f in fichas}


def carregar_itens(cliente, ficha_id):
    return paginar(lambda: cliente.table("ficha_tecnica_itens").select(CAMPOS_ITEM)
                    .eq("ficha_tecnica_id", int(ficha_id)).order("material_codigo"))


def carregar_ficha(cliente, uid, ficha_id):
    rows = (cliente.table("fichas_tecnicas").select(CAMPOS_FICHA)
            .eq("id", int(ficha_id)).eq("usuario_id", uid).execute().data or [])
    if len(rows) != 1:
        raise ValueError("Ficha técnica não encontrada ou acesso negado.")
    return rows[0]


def rotulo_material(codigo, materiais):
    m = materiais.get(str(codigo), {})
    grupo = GRUPOS.get(str(m.get("grupo")), m.get("grupo", "—"))
    sufixo = " · inativo" if m.get("ativo") is False else ""
    return f"{codigo} — {m.get('descricao', 'Material indisponível')} ({m.get('unidade', '—')}; {grupo}){sufixo}"


def titulo_ficha(f, materiais):
    return f"{rotulo_material(str(f['produto_codigo']), materiais)} · Rev. {revisao(f['versao'])} · {STATUS.get(f['status'], f['status'])}"


def material_utilizavel(codigo, produto, materiais):
    m = materiais.get(str(codigo), {})
    return str(codigo) != str(produto) and m.get("ativo") is True and m.get("controla_estoque") is True


def produto_elegivel(codigo, materiais):
    m = materiais.get(str(codigo), {})
    grupo = str(m.get("grupo"))
    return (grupo in GRUPOS and m.get("ativo") is True and
            (grupo != "180" or m.get("controla_estoque") is True))


def assinatura(descricao, base, rendimento, itens):
    """Comparação local canônica; ordem de componentes não é alteração."""
    return (
        str(descricao or "").strip(),
        Decimal(str(base)),
        Decimal(str(rendimento)) if rendimento is not None else None,
        tuple(sorted(
            (str(i["material_codigo"]), Decimal(str(i["quantidade"])),
             i["tipo_consumo"], bool(i["ingrediente_referencia"]))
            for i in itens
        )),
    )


def novo_epoch():
    st.session_state["ft_epoch"] = int(st.session_state.get("ft_epoch", 0)) + 1
    # A nova chave separa os widgets da versão anterior; o Streamlit
    # limpa os widgets não renderizados no próximo rerun.
    return st.session_state["ft_epoch"]


def iniciar_editor(produto, *, ficha=None, itens=None):
    codigo = str(produto["codigo"])
    itens = itens or []
    refs = [str(i["material_codigo"]) for i in itens if i.get("ingrediente_referencia") is True]
    trabalho = {
        "epoch": novo_epoch(),
        "id": int(ficha["id"]) if ficha else None,
        "codigo": codigo,
        "grupo": str(produto["grupo"]),
        "token": int(ficha["controle_edicao"]) if ficha else None,
        "versao": int(ficha["versao"]) if ficha else 1,
        "descricao": str(ficha.get("descricao") or "") if ficha else "",
        "base": numero_br(ficha["quantidade_base"], "") if ficha else "1",
        "rendimento": numero_br(ficha.get("rendimento_padrao"), "") if ficha else "",
        "motivo": ficha.get("motivo_revisao") if ficha else None,
        "ref": refs[0] if len(refs) == 1 else None,
        "itens": {
            str(i["material_codigo"]): {
                "quantidade": numero_br(i["quantidade"], ""),
                "tipo": i["tipo_consumo"],
            }
            for i in itens
        },
        "original": assinatura(
            ficha.get("descricao"), ficha["quantidade_base"],
            ficha.get("rendimento_padrao"), itens
        ) if ficha else None,
        "incerto": False,
    }
    st.session_state["ft_editor"] = trabalho
    return trabalho


def abrir_rascunho(cliente, uid, ficha_id, materiais):
    """O token e a composição são lidos juntos sob uma verificação de estabilidade."""
    primeira = carregar_ficha(cliente, uid, ficha_id)
    if primeira["status"] != "rascunho":
        raise ValueError("A ficha selecionada não está mais em rascunho.")
    itens = carregar_itens(cliente, ficha_id)
    ultima = carregar_ficha(cliente, uid, ficha_id)
    if (ultima["status"] != "rascunho" or
            int(ultima["controle_edicao"]) != int(primeira["controle_edicao"])):
        raise ValueError("A ficha foi alterada durante a consulta. Reabra o rascunho.")
    produto = materiais.get(str(ultima["produto_codigo"]))
    if not produto:
        raise ValueError("O produto não está disponível no cadastro de materiais.")
    return iniciar_editor(produto, ficha=ultima, itens=itens)


def flash(mensagem, area=None):
    st.session_state["ft_flash"] = mensagem
    if area:
        st.session_state["ft_area_pendente"] = area


def selecionar_edicao(ficha_id):
    st.session_state["ft_edicao_pendente"] = int(ficha_id)


def validar_editor(trabalho, materiais):
    """Prepara o payload e uma assinatura normalizada. Erros não chegam ao RPC."""
    erros = []
    itens = []
    base = rendimento = None
    if not produto_elegivel(trabalho["codigo"], materiais):
        erros.append("Produto inativo, indisponível ou PI sem controle de estoque.")
    elif str(materiais[trabalho["codigo"]]["grupo"]) != trabalho["grupo"]:
        erros.append("A classificação do produto foi alterada. Reabra a ficha.")
    try:
        base = decimal_br(trabalho["base"])
        numero_json(base)
    except ValueError as exc:
        erros.append(f"Quantidade base: {exc}")
    try:
        rendimento = decimal_br(trabalho["rendimento"], opcional=True)
        numero_json(rendimento)
    except ValueError as exc:
        erros.append(f"Rendimento padrão: {exc}")
    for codigo, linha in trabalho["itens"].items():
        if not material_utilizavel(codigo, trabalho["codigo"], materiais):
            erros.append(f"{codigo}: material indisponível, inativo ou sem controle de estoque.")
        try:
            q = decimal_br(linha["quantidade"])
            q_json = numero_json(q)
            if linha["tipo"] not in TIPOS:
                raise ValueError("Tipo de consumo inválido.")
            itens.append({
                "material_codigo": codigo,
                "quantidade": q_json,
                "tipo_consumo": linha["tipo"],
                "ingrediente_referencia": codigo == trabalho.get("ref")
            })
        except ValueError as exc:
            erros.append(f"{codigo}: {exc}")
    if trabalho.get("ref") is not None and trabalho["ref"] not in trabalho["itens"]:
        erros.append("O ingrediente de referência não está na composição.")
    if erros:
        return None, None, erros
    payload = {
        "p_produto_codigo": trabalho["codigo"],
        "p_descricao": trabalho["descricao"].strip() or None,
        "p_quantidade_base": numero_json(base),
        "p_rendimento_padrao": numero_json(rendimento),
        "p_itens": itens,
        "p_ficha_tecnica_id": trabalho["id"],
        # Este é o token do momento de abertura, não o token de uma leitura nova.
        "p_controle_edicao": trabalho["token"],
    }
    sig = assinatura(trabalho["descricao"], base, rendimento, itens)
    return payload, sig, []


def pendencias_aprovacao(trabalho, payload):
    if payload is None:
        return ["Corrija os dados antes de solicitar aprovação."]
    itens = payload["p_itens"]
    if not itens:
        return ["Inclua pelo menos um componente."]
    if trabalho["grupo"] == "180":
        refs = [i for i in itens if i["ingrediente_referencia"]]
        if len(refs) != 1:
            return ["PI: selecione exatamente um ingrediente de referência."]
        if refs[0]["tipo_consumo"] != "proporcional":
            return ["PI: o ingrediente de referência deve ter consumo proporcional."]
        if dec_banco(refs[0]["quantidade"]) != dec_banco(payload["p_quantidade_base"]):
            return ["PI: a quantidade base deve ser igual à quantidade do ingrediente de referência."]
    return []


def estado_desatualizado(trabalho, fichas):
    if trabalho["id"] is None:
        return any(str(f["produto_codigo"]) == trabalho["codigo"] for f in fichas.values())
    atual = fichas.get(trabalho["id"])
    return (atual is None or atual["status"] != "rascunho" or
            int(atual["controle_edicao"]) != trabalho["token"])


def tabela_fichas(fichas, materiais):
    return [{
        "Código": str(f["produto_codigo"]),
        "Produto": materiais.get(str(f["produto_codigo"]), {}).get("descricao", "Não disponível"),
        "Grupo": GRUPOS.get(str(materiais.get(str(f["produto_codigo"]), {}).get("grupo")), "—"),
        "Revisão": revisao(f["versao"]),
        "Situação": STATUS.get(f["status"], f["status"]),
        "Base": numero_br(f["quantidade_base"]),
        "Rendimento padrão": numero_br(f.get("rendimento_padrao")),
        "Aprovada em": data_br(f.get("aprovado_em")),
    } for f in fichas]


def detalhes_ficha(cliente, f, materiais, uid):
    m = materiais.get(str(f["produto_codigo"]), {})
    st.subheader(f"{m.get('descricao', f['produto_codigo'])} — Rev. {revisao(f['versao'])}")
    st.caption(f"Código {f['produto_codigo']} · {GRUPOS.get(str(m.get('grupo')), '—')} · {STATUS.get(f['status'], f['status'])}")
    a, b, c = st.columns(3)
    a.metric("Quantidade base", numero_br(f["quantidade_base"]))
    b.metric("Rendimento padrão", (numero_br(f["rendimento_padrao"]) + " " + m.get("unidade", ""))
             if f.get("rendimento_padrao") is not None else "—")
    c.metric("Revisão", revisao(f["versao"]))
    itens = carregar_itens(cliente, f["id"])
    if itens:
        linhas = []
        for i in itens:
            mat = materiais.get(str(i["material_codigo"]), {})
            linhas.append({
                "Código": str(i["material_codigo"]),
                "Componente": mat.get("descricao", "Não disponível"),
                "Quantidade": numero_br(i["quantidade"]),
                "Unidade": mat.get("unidade", "—"),
                "Consumo": TIPOS.get(i["tipo_consumo"], i["tipo_consumo"]),
                "Referência": "Sim" if i["ingrediente_referencia"] else "Não",
            })
        st.dataframe(linhas, width="stretch", hide_index=True)
    else:
        st.info("Nenhum componente cadastrado nesta ficha.")
    if f.get("descricao"):
        with st.expander("Descrição e modo de preparo", expanded=False):
            st.write(f["descricao"])
    st.caption(f"Elaborada em: {data_br(f.get('criado_em'))} · ID interno: {f['id']}")
    st.write(f"**Aprovação:** {data_br(f.get('aprovado_em'))}")
    if f.get("aprovado_por"):
        responsavel = "Seu usuário" if str(f["aprovado_por"]) == uid else str(f["aprovado_por"])
        st.write(f"**Aprovada por:** {responsavel}")
    if f["status"] == "inativa":
        st.write(f"**Encerramento da vigência:** {data_br(f.get('inativado_em'))}")
    if f.get("motivo_revisao"):
        st.write("**Motivo da revisão:**", f["motivo_revisao"])
    return itens


def abrir_com_feedback(cliente, uid, ficha_id, materiais, area="Editar / revisar"):
    try:
        abrir_rascunho(cliente, uid, ficha_id, materiais)
    except Exception as exc:
        st.error(str(exc) if isinstance(exc, ValueError) else erro_seguro(exc))
        return
    selecionar_edicao(ficha_id)
    st.session_state["ft_area_pendente"] = area
    st.rerun()


def render_editor(cliente, uid, trabalho, materiais, fichas):
    p = trabalho["codigo"]
    prefixo = f"ft_w_{trabalho['epoch']}_"
    salvo = trabalho["id"] is not None
    stale = estado_desatualizado(trabalho, fichas)
    if stale or trabalho.get("incerto"):
        st.warning("A cópia local não está mais garantida como atual. Consulte o estado no banco antes de continuar.")
        if salvo and trabalho["id"] in fichas and fichas[trabalho["id"]]["status"] == "rascunho":
            if st.button("Recarregar rascunho (descarta alterações locais)", key=prefixo+"recarregar"):
                abrir_com_feedback(cliente, uid, trabalho["id"], materiais)
        else:
            if st.button("Fechar edição e consultar os registros", key=prefixo+"fechar_incerto"):
                st.session_state.pop("ft_editor", None)
                st.session_state["ft_area_pendente"] = "Consultar"
                st.rerun()
        return

    st.subheader(f"{materiais.get(p, {}).get('descricao', p)} — Rev. {revisao(trabalho['versao'])}")
    st.caption(f"Código {p} · {GRUPOS.get(trabalho['grupo'], trabalho['grupo'])} · Em elaboração")
    if trabalho.get("motivo"):
        st.write("**Motivo da revisão:**", trabalho["motivo"])

    trabalho["descricao"] = st.text_area("Descrição ou observação da ficha", value=trabalho["descricao"],
                                         key=prefixo+"descricao")
    col1, col2 = st.columns(2)
    unidade = materiais.get(p, {}).get("unidade", "")
    rotulo_base = "Quantidade base do ingrediente de referência" if trabalho["grupo"] == "180" else f"Quantidade base do PA ({unidade})"
    trabalho["base"] = col1.text_input(rotulo_base, value=trabalho["base"], key=prefixo+"base",
                                      help="Use vírgula ou ponto decimal, com até 6 casas decimais.")
    trabalho["rendimento"] = col2.text_input(
        f"Rendimento padrão ({unidade}) — opcional", value=trabalho["rendimento"],
        key=prefixo+"rendimento", help="Deixe vazio quando não houver rendimento padrão definido.")

    st.markdown("### Composição")
    disponiveis = [c for c in sorted(materiais, key=lambda c: (materiais[c].get("descricao", "").casefold(), c))
                  if material_utilizavel(c, p, materiais) and c not in trabalho["itens"]]
    add_key = prefixo+"novo_material"
    opcoes = [None] + disponiveis
    if st.session_state.get(add_key) not in opcoes:
        st.session_state[add_key] = None
    a, b = st.columns([5, 1], vertical_alignment="bottom")
    escolhido = a.selectbox("Adicionar componente", opcoes, key=add_key,
                            format_func=lambda c: "Selecione um material" if c is None else rotulo_material(c, materiais))
    adicionar = b.button("Adicionar", key=prefixo+"adicionar", disabled=escolhido is None)
    remover_codigo = None

    if not trabalho["itens"]:
        st.info("Composição vazia. Você pode salvar o rascunho e incluir os componentes posteriormente.")
    else:
        # Os campos são persistidos na cópia de trabalho, não no banco, a cada rerun.
        for codigo in list(trabalho["itens"]):
            linha = trabalho["itens"][codigo]
            c1, c2, c3, c4 = st.columns([4, 2, 2, 1], vertical_alignment="bottom")
            c1.write(rotulo_material(codigo, materiais))
            if not material_utilizavel(codigo, p, materiais):
                c1.warning("Componente indisponível para novo salvamento.")
            linha["quantidade"] = c2.text_input("Quantidade", value=linha["quantidade"],
                                               key=prefixo+"q_"+codigo)
            tipo_atual = linha["tipo"] if linha["tipo"] in TIPOS else "proporcional"
            linha["tipo"] = c3.selectbox("Tipo de consumo", list(TIPOS),
                                         index=list(TIPOS).index(tipo_atual),
                                         format_func=lambda t: TIPOS[t],
                                         key=prefixo+"tipo_"+codigo)
            if c4.button("Remover", key=prefixo+"remover_"+codigo):
                remover_codigo = codigo

        ref_key = prefixo+"referencia"
        ref_opcoes = [None] + list(trabalho["itens"])
        if ref_key not in st.session_state:
            st.session_state[ref_key] = trabalho["ref"] if trabalho["ref"] in ref_opcoes else None
        elif st.session_state[ref_key] not in ref_opcoes:
            st.session_state[ref_key] = None
        trabalho["ref"] = st.selectbox(
            "Ingrediente de referência" + (" — necessário para aprovar PI" if trabalho["grupo"] == "180" else " — opcional para PA"),
            ref_opcoes, key=ref_key,
            format_func=lambda c: "Nenhum" if c is None else rotulo_material(c, materiais))

    if not trabalho["itens"]:
        trabalho["ref"] = None
    # Só alterar a composição depois de ler todos os widgets desta execução.
    # Isso evita perder outras quantidades digitadas na mesma interação.
    if remover_codigo is not None:
        del trabalho["itens"][remover_codigo]
        if trabalho["ref"] == remover_codigo:
            trabalho["ref"] = None
        st.rerun()
    if adicionar and escolhido is not None:
        trabalho["itens"][escolhido] = {"quantidade": "", "tipo": "proporcional"}
        st.rerun()
    payload, sig, erros = validar_editor(trabalho, materiais)
    alterado = (not salvo or sig is None or sig != trabalho["original"])
    if erros:
        for erro in erros:
            st.error(erro)
    else:
        pendencias = pendencias_aprovacao(trabalho, payload)
        for pendencia in pendencias:
            st.caption(pendencia)

    st.divider()
    if salvo and alterado:
        st.info("Existem alterações locais não salvas.")
    if st.button("Salvar rascunho", type="primary", key=prefixo+"salvar",
                 disabled=(payload is None or (salvo and not alterado))):
        try:
            resultado = cliente.rpc("salvar_rascunho_ficha_tecnica_conferido", payload).execute().data
            novo_id = id_rpc(resultado)
        except Exception as exc:
            trabalho["incerto"] = True
            st.error(f"Não foi possível confirmar o salvamento: {erro_seguro(exc)}. Recarregue antes de repetir.")
            return
        try:
            abrir_rascunho(cliente, uid, novo_id, materiais)
        except Exception:
            trabalho["incerto"] = True
            st.warning(f"Rascunho {novo_id} salvo. Não foi possível recarregá-lo; consulte o registro antes de continuar.")
            return
        selecionar_edicao(novo_id)
        flash(f"Ficha {p} — Rev. {revisao(trabalho['versao'])} salva em rascunho.", "Editar / revisar")
        st.rerun()

    if not salvo:
        st.caption("A ficha só será criada no banco quando o rascunho for salvo.")
        return

    st.markdown("### Aprovação")
    pendencias = pendencias_aprovacao(trabalho, payload)
    autorizar = st.checkbox(
        "Conferi a composição salva e autorizo a liberação desta revisão.",
        key=prefixo+"autoriza")
    st.caption("Se houver uma revisão vigente, ela será inativada após a aprovação. "
               "Ordens de produção pendentes ou uma composição idêntica podem bloquear a operação.")
    liberada = aprovacao_habilitada()
    if not liberada:
        st.info("A aprovação está desabilitada para homologação. Habilite apenas no ambiente de testes apropriado.")
    if st.button("Aprovar e ativar revisão", type="primary", key=prefixo+"aprovar",
                 disabled=(not liberada or alterado or bool(pendencias) or not autorizar)):
        try:
            cliente.rpc("ativar_ficha_tecnica_conferida", {
                "p_ficha_tecnica_id": trabalho["id"],
                "p_controle_edicao": trabalho["token"],
            }).execute()
        except Exception as exc:
            # Mesmo em falha de comunicação, não repetir aprovação sem consultar.
            trabalho["incerto"] = True
            st.error(f"Não foi possível confirmar a aprovação: {erro_seguro(exc)}. Consulte o status antes de repetir.")
            return
        st.session_state.pop("ft_editor", None)
        flash(f"Ficha {p} — Rev. {revisao(trabalho['versao'])} aprovada e ativada.", "Consultar")
        st.rerun()

    with st.expander("Descartar rascunho"):
        st.warning("Esta ação exclui apenas a revisão em elaboração e seus componentes. "
                   "Revisões anteriormente aprovadas são preservadas. Alterações locais também serão perdidas.")
        descartar = st.checkbox("Autorizo o descarte definitivo deste rascunho.", key=prefixo+"autoriza_descarte")
        if st.button("Descartar rascunho", key=prefixo+"descartar", disabled=not descartar):
            try:
                cliente.rpc("descartar_rascunho_ficha_tecnica_conferido", {
                    "p_ficha_tecnica_id": trabalho["id"],
                    "p_controle_edicao": trabalho["token"],
                }).execute()
            except Exception as exc:
                trabalho["incerto"] = True
                st.error(f"Não foi possível confirmar o descarte: {erro_seguro(exc)}. Consulte o status antes de repetir.")
                return
            st.session_state.pop("ft_editor", None)
            flash("Rascunho descartado. O histórico das revisões aprovadas foi preservado.", "Consultar")
            st.rerun()


def filtros_fichas(fichas, materiais):
    a, b, c = st.columns([1, 1, 2])
    grupo = a.selectbox("Grupo", ["Todos", "PI", "PA"], key="ft_cons_grupo")
    situacao = b.selectbox("Situação", ["Vigente", "Em elaboração", "Obsoleta", "Todas"], key="ft_cons_status")
    busca = c.text_input("Pesquisar código ou produto", key="ft_cons_busca").strip().casefold()
    filtrados = []
    for f in fichas.values():
        m = materiais.get(str(f["produto_codigo"]), {})
        if grupo != "Todos" and GRUPOS.get(str(m.get("grupo"))) != grupo:
            continue
        if situacao != "Todas" and STATUS.get(f["status"]) != situacao:
            continue
        if busca and busca not in f"{f['produto_codigo']} {m.get('descricao', '')}".casefold():
            continue
        filtrados.append(f)
    return sorted(filtrados, key=lambda f: (str(f["produto_codigo"]), -int(f["versao"])))


def consultar(cliente, materiais, fichas, uid):
    lista = filtros_fichas(fichas, materiais)
    if not lista:
        st.info("Nenhuma ficha encontrada para os filtros selecionados.")
        return
    st.dataframe(tabela_fichas(lista, materiais), width="stretch", hide_index=True)
    ids = {int(f["id"]): f for f in lista}
    escolhido = st.selectbox("Consultar composição da ficha", list(ids),
                             format_func=lambda i: titulo_ficha(ids[i], materiais), key="ft_cons_id")
    detalhes_ficha(cliente, ids[escolhido], materiais, uid)


def historico(cliente, materiais, fichas, uid):
    codigos = sorted({str(f["produto_codigo"]) for f in fichas.values()},
                     key=lambda c: (materiais.get(c, {}).get("descricao", "").casefold(), c))
    if not codigos:
        st.info("Nenhum histórico de fichas técnicas disponível.")
        return
    codigo = st.selectbox("Produto", codigos, format_func=lambda c: rotulo_material(c, materiais), key="ft_hist_prod")
    lista = sorted([f for f in fichas.values() if str(f["produto_codigo"]) == codigo],
                   key=lambda f: int(f["versao"]), reverse=True)
    linhas = []
    for f in lista:
        rev = {
            "Revisão": revisao(f["versao"]),
            "Situação": STATUS.get(f["status"], f["status"]),
            "Motivo": f.get("motivo_revisao") or "Não registrado",
            "Elaboração": data_br(f.get("criado_em")),
            "Aprovação": data_br(f.get("aprovado_em")),
            "Fim da vigência": data_br(f.get("inativado_em")) if f["status"] == "inativa" else "—",
        }
        linhas.append(rev)
    st.dataframe(linhas, width="stretch", hide_index=True)
    ids = {int(f["id"]): f for f in lista}
    escolha = st.selectbox("Consultar revisão", list(ids), key="ft_hist_rev",
                           format_func=lambda i: f"Rev. {revisao(ids[i]['versao'])} — {STATUS.get(ids[i]['status'])}")
    detalhes_ficha(cliente, ids[escolha], materiais, uid)


def novo_cadastro(cliente, uid, materiais, fichas):
    cadastrados = {str(f["produto_codigo"]) for f in fichas.values()}
    candidatos = sorted([c for c in materiais
                         if produto_elegivel(c, materiais) and c not in cadastrados],
                        key=lambda c: (materiais[c].get("descricao", "").casefold(), c))
    trabalho = st.session_state.get("ft_editor")
    if not candidatos:
        st.info("Não há PI ou PA elegível sem ficha técnica. Cadastre o produto em Materiais e produtos "
                "(PI deve controlar estoque), ou utilize Editar / revisar para produtos já cadastrados.")
    else:
        codigo = st.selectbox("Produto sem ficha técnica", candidatos, key="ft_novo_codigo",
                              format_func=lambda c: rotulo_material(c, materiais))
        tem_local = bool(trabalho)
        if st.button("Iniciar cadastro" if not tem_local else "Abrir novo cadastro (descarta a cópia local)",
                     key="ft_novo_iniciar"):
            iniciar_editor(materiais[codigo])
            st.rerun()
    if trabalho and trabalho["id"] is None:
        render_editor(cliente, uid, trabalho, materiais, fichas)
    elif trabalho:
        st.caption("Já existe um editor aberto em Editar / revisar. Os rascunhos salvos permanecem no banco.")


def edicao(cliente, uid, materiais, fichas):
    trabalho = st.session_state.get("ft_editor")
    lista = sorted([f for f in fichas.values() if f["status"] in ("ativa", "rascunho")],
                   key=lambda f: (str(f["produto_codigo"]), -int(f["versao"])))
    ids = {int(f["id"]): f for f in lista}
    if not ids:
        st.info("Não há fichas ativas ou em elaboração. Utilize Novo cadastro.")
        return
    if "ft_edicao_pendente" in st.session_state:
        pendente = st.session_state.pop("ft_edicao_pendente")
        if pendente in ids:
            st.session_state["ft_edicao_id"] = pendente
    if st.session_state.get("ft_edicao_id") not in ids:
        st.session_state["ft_edicao_id"] = next(iter(ids))
    escolha = st.selectbox("Ficha técnica", list(ids), key="ft_edicao_id",
                           format_func=lambda i: titulo_ficha(ids[i], materiais))
    f = ids[escolha]
    if f["status"] == "ativa":
        st.caption("A revisão vigente não pode ser editada diretamente.")
        rascunho = next((r for r in lista if r["produto_codigo"] == f["produto_codigo"] and
                         r["status"] == "rascunho"), None)
        if rascunho:
            st.info(f"Já existe uma Rev. {revisao(rascunho['versao'])} em elaboração.")
            if st.button("Abrir revisão em elaboração (descarta a cópia local)", key="ft_abrir_existente"):
                abrir_com_feedback(cliente, uid, rascunho["id"], materiais)
        else:
            motivo = st.text_area("Motivo da nova revisão", max_chars=300, key=f"ft_motivo_{escolha}")
            rotulo = "Criar nova revisão"
            if trabalho and trabalho.get("id") != escolha:
                rotulo += " (descarta a cópia local)"
            if st.button(rotulo, type="primary", disabled=not motivo.strip(),
                         key=f"ft_criar_{escolha}"):
                try:
                    resposta = cliente.rpc("criar_revisao_ficha_tecnica", {
                        "p_ficha_tecnica_id": escolha,
                        "p_motivo": motivo.strip(),
                    }).execute().data
                    nova = id_rpc(resposta)
                except Exception as exc:
                    st.error(f"Não foi possível confirmar a criação: {erro_seguro(exc)}. "
                             "Consulte os rascunhos antes de repetir.")
                    return
                try:
                    abrir_rascunho(cliente, uid, nova, materiais)
                except Exception:
                    st.warning(f"Revisão {nova} criada, mas não foi possível abrir. Consulte os rascunhos.")
                    return
                selecionar_edicao(nova)
                flash("Nova revisão criada. A ficha vigente foi preservada.", "Editar / revisar")
                st.rerun()
        if trabalho and trabalho["id"] is not None and trabalho["id"] != escolha:
            st.caption("Há outra ficha aberta localmente. Selecione e carregue esse rascunho para editar.")
        return

    if not trabalho or trabalho["id"] != escolha:
        if st.button("Carregar rascunho" if not trabalho else "Carregar selecionado (descarta a cópia local)",
                     key="ft_carregar_rascunho"):
            abrir_com_feedback(cliente, uid, escolha, materiais)
        return
    render_editor(cliente, uid, trabalho, materiais, fichas)


def main():
    st.title("📋 EL PATRÓN — Fichas técnicas")
    try:
        cliente = conectar_supabase()
        user = cliente.auth.get_user().user
        if user is None:
            st.error("Entre no sistema para acessar as fichas técnicas.")
            st.stop()
        uid = str(user.id)
    except Exception as exc:
        st.error(f"Não foi possível acessar as fichas técnicas: {erro_seguro(exc)}")
        st.stop()

    # Nenhuma cópia de trabalho de outro usuário pode permanecer carregada.
    if st.session_state.get("ft_uid") != uid:
        for chave in list(st.session_state):
            if str(chave).startswith("ft_"):
                del st.session_state[chave]
        st.session_state["ft_uid"] = uid

    msg = st.session_state.pop("ft_flash", None)
    if msg:
        st.success(msg)
    try:
        materiais, fichas = carregar_catalogo(cliente, uid)
    except Exception as exc:
        st.error(f"Não foi possível consultar as fichas: {erro_seguro(exc)}")
        st.stop()

    try:
        administrador = cliente.rpc("eh_administrador").execute().data is True
    except Exception:
        administrador = False
        st.warning("Não foi possível verificar o perfil administrativo. O módulo está em consulta somente.")

    if not administrador:
        st.caption("A criação, edição, aprovação e descarte de fichas exigem perfil administrador.")
    areas = AREAS if administrador else ["Consultar", "Histórico"]
    if "ft_area_pendente" in st.session_state:
        pendente = st.session_state.pop("ft_area_pendente")
        if pendente in areas:
            st.session_state["ft_area"] = pendente
    if st.session_state.get("ft_area") not in areas:
        st.session_state["ft_area"] = "Consultar" if "Consultar" in areas else areas[0]
    area = st.radio("Área", areas, horizontal=True, label_visibility="collapsed", key="ft_area")
    try:
        if area == "Novo cadastro" and administrador:
            novo_cadastro(cliente, uid, materiais, fichas)
        elif area == "Editar / revisar" and administrador:
            edicao(cliente, uid, materiais, fichas)
        elif area == "Histórico":
            historico(cliente, materiais, fichas, uid)
        else:
            consultar(cliente, materiais, fichas, uid)
    except Exception as exc:
        st.error(f"Não foi possível concluir a consulta: {erro_seguro(exc)}")


if __name__ == "__main__":
    main()
