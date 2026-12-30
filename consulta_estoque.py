"""El Patrón — consulta de estoque e valorização, exclusivamente para leitura."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import unicodedata

import streamlit as st
from database_supabase import conectar_supabase

GRUPOS = {
    "010": "ME",
    "020": "MP",
    "030": "PA",
    "140": "OPEX",
    "180": "PI",
}
CAMPOS_MATERIAL = "codigo,descricao,unidade,grupo,ativo,controla_estoque"
ZERO = Decimal("0")


def decimal_validado(valor):
    """Não converte nulos, NaN ou valores inválidos para zero."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        d = Decimal(str(valor))
        return d if d.is_finite() else None
    except (InvalidOperation, TypeError, ValueError):
        return None


def formatar_numero(valor, casas=None):
    if valor is None:
        return "—"
    if casas is None:
        texto = format(valor, ",f")
        if "." in texto:
            texto = texto.rstrip("0").rstrip(".")
    else:
        with localcontext() as ctx:
            ctx.prec = max(50, len(valor.as_tuple().digits) + casas + 4)
            arredondado = valor.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
            texto = f"{arredondado:,.{casas}f}"
    return texto.replace(",", "#").replace(".", ",").replace("#", ".")


def moeda(valor, casas=2):
    return "—" if valor is None else "R$ " + formatar_numero(valor, casas)


def normalizar(texto):
    return "".join(
        c for c in unicodedata.normalize("NFKD", str(texto or "").casefold())
        if not unicodedata.combining(c)
    )


def rotulo_grupo(grupo):
    return f"{grupo} — {GRUPOS[grupo]}" if grupo in GRUPOS else (grupo or "Não identificado")


def catalogo(cliente, tamanho=200):
    """Ordenação estável, com paginação onde a API já é utilizada no ERP."""
    dados = []
    inicio = 0
    while True:
        resposta = (
            cliente.table("materiais").select(CAMPOS_MATERIAL).order("codigo")
            .range(inicio, inicio + tamanho - 1).execute()
        )
        lote = resposta.data
        if not isinstance(lote, list):
            raise ValueError("Não foi possível obter o cadastro de materiais.")
        dados.extend(lote)
        if len(lote) < tamanho:
            return dados
        inicio += len(lote)


def carregar(cliente):
    """A RPC é a única fonte de saldo, custo médio e valor do estoque."""
    materiais = catalogo(cliente)
    # Mesma assinatura de RPC já utilizada pelo módulo de produção de PI.
    resposta = cliente.rpc("consultar_custo_medio_estoque").execute()
    estoque = resposta.data
    if not isinstance(estoque, list):
        raise ValueError("Resposta de estoque inválida.")
    # A API usualmente limita a consulta a 1.000 linhas. Não exibir um
    # total possivelmente truncado nem simular a ausência dos demais itens.
    if len(estoque) >= 1000 or len(materiais) >= 1000:
        raise ValueError("Volume de dados exige revisão da paginação da consulta de estoque.")
    return montar_linhas(materiais, estoque)


def indexar(lista, campo):
    indice = {}
    for item in lista:
        codigo = item.get(campo)
        if not isinstance(codigo, str) or not codigo.strip() or codigo in indice:
            raise ValueError("Código ausente ou duplicado na consulta de estoque.")
        indice[codigo] = item
    return indice


def montar_linhas(materiais, estoque):
    mats = indexar(materiais, "codigo")
    saldos = indexar(estoque, "material_codigo")
    # Inclui os itens controlados ainda sem retorno da RPC e qualquer item
    # já movimentado, inclusive inativo ou com controle de estoque desmarcado.
    codigos = set(saldos) | {c for c, m in mats.items() if m.get("controla_estoque") is True}
    linhas = []
    for codigo in sorted(codigos):
        m = mats.get(codigo, {})
        e = saldos.get(codigo)
        alertas = []
        if codigo not in mats:
            alertas.append("Cadastro não disponível")
        elif m.get("controla_estoque") is not True:
            alertas.append("Sem controle de estoque no cadastro")
        if e is None:
            saldo = custo = valor = None
            situacao = "Sem registro de estoque"
        else:
            saldo = decimal_validado(e.get("saldo"))
            custo = decimal_validado(e.get("custo_medio"))
            valor = decimal_validado(e.get("valor_estoque"))
            if saldo is None or saldo < ZERO:
                alertas.append("Saldo inválido")
                situacao = "Pendência"
                saldo = None
            elif saldo == ZERO:
                situacao = "Sem saldo"
                # Não há custo médio de estoque disponível para saldo zero.
                custo = None
                if valor != ZERO:
                    alertas.append("Valor incompatível com saldo zero")
                    valor = None
            else:
                situacao = "Com saldo"
                if custo is None or custo < ZERO:
                    custo = None
                    alertas.append("Custo não disponível")
                if valor is None or valor < ZERO:
                    valor = None
                    alertas.append("Valor de estoque não disponível")
                if custo is not None and valor is not None and ((custo == ZERO) != (valor == ZERO)):
                    alertas.append("Custo e valor incompatíveis")
            if saldo is None:
                custo = valor = None
        linhas.append({
            "codigo": codigo,
            "descricao": m.get("descricao") or "Material não identificado",
            "grupo": str(m.get("grupo") or ""),
            "unidade": m.get("unidade") or "—",
            "ativo": m.get("ativo"),
            "saldo": saldo,
            "custo": custo,
            "valor": valor,
            "situacao": situacao,
            "alertas": alertas,
            "tem_registro": e is not None,
        })
    return sorted(linhas, key=lambda l: (l["grupo"], l["codigo"]))


def filtrar(linhas, grupo=None, situacao="Todos", busca=""):
    termos = normalizar(busca).split()
    saida = []
    for l in linhas:
        if grupo is not None and grupo != l["grupo"]:
            continue
        if situacao == "Pendências":
            if not l["alertas"]:
                continue
        elif situacao != "Todos" and situacao != l["situacao"]:
            continue
        texto = normalizar(l["codigo"] + " " + l["descricao"])
        if not all(t in texto for t in termos):
            continue
        saida.append(l)
    return saida


def resumo(linhas):
    # O total usa apenas valores devolvidos pelo banco, antes do arredondamento
    # visual. Não soma quantidades de unidades diferentes nem soma preços.
    com_registro = [l for l in linhas if l["tem_registro"]]
    sem_registro = len(linhas) - len(com_registro)
    pendencias = sum(bool(l["alertas"]) for l in linhas)
    incompleto = sem_registro > 0 or pendencias > 0 or any(
        l["valor"] is None for l in com_registro
    )
    with localcontext() as ctx:
        ctx.prec = 80
        total = sum((l["valor"] for l in com_registro if l["valor"] is not None), ZERO)
    return {
        "total": total,
        "incompleto": incompleto,
        "com_saldo": sum(l["saldo"] is not None and l["saldo"] > ZERO for l in linhas),
        "sem_registro": sem_registro,
        "pendencias": pendencias,
        "com_valor": sum(l["valor"] is not None for l in com_registro),
    }


def tabela(linhas):
    return [{
        "Código": l["codigo"],
        "Descrição": l["descricao"],
        "Grupo": rotulo_grupo(l["grupo"]),
        "Unidade": l["unidade"],
        "Saldo": formatar_numero(l["saldo"]),
        "Custo médio unitário": moeda(l["custo"], 4),
        "Valor em estoque": moeda(l["valor"], 2),
        "Cadastro": "Ativo" if l["ativo"] is True else (
            "Inativo" if l["ativo"] is False else "Não identificado"
        ),
        "Situação": l["situacao"],
        "Atenção": "; ".join(l["alertas"]) or "—",
    } for l in linhas]


def main():
    st.title("📦 Consulta de Estoque")
    # Não usa cache global nem credenciais de serviço: consulta com a sessão
    # autenticada da aplicação. O banco continua responsável pelas permissões.
    if st.button("Atualizar consulta", key="estoque_atualizar"):
        # O clique do Streamlit já reexecuta o script.
        pass
    try:
        cliente = conectar_supabase()
        if cliente.auth.get_user().user is None:
            st.error("Entre no sistema para consultar o estoque.")
            st.stop()
        linhas = carregar(cliente)
    except Exception as exc:
        print(f"Consulta de estoque: {type(exc).__name__}: {exc}", flush=True)
        st.error("Não foi possível consultar saldo e custo médio. Confira a conexão e os logs. Nenhum total foi calculado.")
        st.stop()

    grupos = sorted({l["grupo"] for l in linhas})
    a, b, c = st.columns([1, 1, 2])
    grupo = a.selectbox("Grupo", [None] + grupos,
                        format_func=lambda g: "Todos" if g is None else rotulo_grupo(g),
                        key="estoque_grupo")
    situacao = b.selectbox("Situação do estoque",
                          ["Todos", "Com saldo", "Sem saldo", "Sem registro de estoque", "Pendências"],
                          key="estoque_situacao")
    busca = c.text_input("Pesquisar código ou descrição", key="estoque_busca")
    exibidas = filtrar(linhas, grupo, situacao, busca)

    if not exibidas:
        st.info("Nenhum material corresponde aos filtros.")
        return

    r = resumo(exibidas)
    a, b, c = st.columns(3)
    a.metric("Materiais encontrados", len(exibidas))
    b.metric("Materiais com saldo", r["com_saldo"])
    c.metric("Valor conhecido (filtro)" if r["incompleto"] else "Valor total (filtro)",
             moeda(r["total"]) if r["com_valor"] else "—")
    if r["incompleto"]:
        st.warning(
            f'{r["sem_registro"]} material(is) sem registro retornado e '
            f'{r["pendencias"]} com pendências de dados/cadastro. '
            "O valor exibido considera apenas os valores disponíveis; não é um total integral garantido."
        )
    st.dataframe(tabela(exibidas), width="stretch", hide_index=True)
    st.caption("Custo médio unitário: 4 casas decimais. Valor em estoque: 2 casas na apresentação. "
               "O total utiliza os valores originais do banco. Custo médio sem saldo aparece como —. "
               "Esta consulta não cria movimentações nem altera fichas técnicas.")


if __name__ == "__main__":
    main()
