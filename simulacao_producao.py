
import streamlit as st

from database_supabase import conectar_supabase

st.title("🧪 EL PATRÓN — Simulação de Produção")

st.info(
    "Ambiente de testes: nenhuma movimentação "
    "de estoque será realizada."
)

st.subheader("Frango Cozido e Desfiado")

try:
    cliente = conectar_supabase()

    resposta = (
        cliente.table("ficha_tecnica_itens")
        .select(
            "material_codigo, quantidade, "
            "ingrediente_referencia, tipo_consumo"
        )
        .eq("ficha_tecnica_id", 1)
        .execute()
    )

    itens = resposta.data or []

    if not itens:
        st.error("A ficha técnica não possui materiais cadastrados.")
        st.stop()

    codigos = [item["material_codigo"] for item in itens]

    materiais_resposta = (
        cliente.table("materiais")
        .select("codigo, descricao, unidade")
        .in_("codigo", codigos)
        .execute()
    )

    materiais = {
        material["codigo"]: material
        for material in (materiais_resposta.data or [])
    }

    custos_resposta = (
        cliente.rpc("consultar_custo_medio_estoque")
        .execute()
    )

    custos_materiais = {
        str(item["material_codigo"]): item
        for item in (custos_resposta.data or [])
    }

except Exception as erro:
    st.error(f"Erro ao consultar a ficha técnica: {erro}")
    st.stop()

referencias = [
    item for item in itens
    if item["ingrediente_referencia"] is True
]

if len(referencias) != 1:
    st.error(
        "A ficha técnica precisa ter exatamente "
        "um ingrediente de referência."
    )
    st.stop()

referencia = referencias[0]
quantidade_referencia = float(referencia["quantidade"])

if quantidade_referencia <= 0:
    st.error(
        "A quantidade do ingrediente de referência "
        "deve ser maior que zero."
    )
    st.stop()

if referencia.get("tipo_consumo") != "proporcional":
    st.error(
        "O ingrediente de referência precisa "
        "ter consumo proporcional."
    )
    st.stop()

peso_frango = st.number_input(
    "Peso real do frango (kg)",
    min_value=0.0,
    value=2.000,
    step=0.050,
    format="%.3f"
)

if peso_frango <= 0:
    st.error("Informe um peso inicial maior que zero.")
    st.stop()

fator = peso_frango / quantidade_referencia

peso_final = st.number_input(
    "Peso final do frango pronto para uso (kg)",
    min_value=0.0,
    value=0.0,
    step=0.001,
    format="%.3f"
)

if peso_final > 0:
    diferenca_massa = peso_frango - peso_final

    if diferenca_massa >= 0:
        st.metric(
            "Perda líquida de massa",
            f"{diferenca_massa:.3f} kg"
        )
    else:
        st.metric(
            "Ganho líquido de massa",
            f"{abs(diferenca_massa):.3f} kg"
        )

    rendimento = (peso_final / peso_frango) * 100

    st.metric(
        "Rendimento real do lote",
        f"{rendimento:.2f}%"
    )

    if peso_final > peso_frango:
        st.warning(
            "O peso final é maior que o peso inicial. "
            "Confira as pesagens e os ingredientes adicionados."
        )
else:
    st.info(
        "Informe o peso final do frango pronto "
        "para calcular o rendimento."
    )

st.subheader("Materiais necessários")

custo_total_lote = 0.0
dados_custeio = []
estoque_suficiente = True

for item in itens:
    
    codigo = item["material_codigo"]
    material = materiais.get(codigo)

    if material is None:
        st.error(f"Material {codigo} não encontrado no cadastro.")
        st.stop()

    descricao = material["descricao"]
    unidade = material["unidade"]
    tipo = item.get("tipo_consumo") or "proporcional"
    quantidade_base = float(item["quantidade"])

    if tipo == "proporcional":
        quantidade = quantidade_base * fator

    elif tipo == "fixo":
        quantidade = quantidade_base

    elif tipo == "variavel":
        quantidade = st.number_input(
            f"Quantidade utilizada — {descricao} ({unidade})",
            min_value=0.0,
            value=quantidade_base,
            step=1.0 if unidade == "un" else 0.001,
            format="%.0f" if unidade == "un" else "%.3f",
            key=f"consumo_variavel_{codigo}"
        )

    else:
        st.error(
            f"Tipo de consumo inválido para {descricao}: {tipo}"
        )
        st.stop()

    # Consulta o saldo e o custo médio do material
    custo_info = custos_materiais.get(str(codigo))

    if custo_info is None:
        st.error(f"Material {descricao} sem histórico de estoque.")
        st.stop()

    saldo = float(custo_info["saldo"])
    custo_medio = float(custo_info["custo_medio"])

    # Verifica disponibilidade
    if quantidade > saldo:
        estoque_suficiente = False
        st.warning(
            f"Estoque insuficiente: {descricao}. "
            f"Necessário: {quantidade:.3f} {unidade}. "
            f"Disponível: {saldo:.3f} {unidade}."
        )

    # Calcula custo do material
    custo_material = quantidade * custo_medio
    custo_total_lote += custo_material

    dados_custeio.append({
        "Material": descricao,
        "Quantidade": round(quantidade, 3),
        "Unidade": unidade,
        "Custo médio (R$)": round(custo_medio, 4),
        "Custo total (R$)": round(custo_material, 2)
    })
    
    if tipo != "variavel":
        if unidade == "kg" and quantidade < 1:
            st.write(
                f"{descricao}: {quantidade * 1000:.2f} g"
            )
        else:
            st.write(
                f"{descricao}: {quantidade:.3f} {unidade}"
            )
    st.divider()
    st.subheader("💰 Custo da Produção")

    st.dataframe(
        dados_custeio,
        use_container_width=True,
        hide_index=True
     )

    st.metric(
        "Custo total do lote",
        f"R$ {custo_total_lote:.2f}"
     )

    if peso_final > 0:
        custo_por_kg = custo_total_lote / peso_final

    st.metric(
        "Custo do PI por kg",
        f"R$ {custo_por_kg:.2f}"
    )
    else:
    st.warning(
        "Informe o peso final produzido "
        "para calcular o custo por kg."
    )

    if not estoque_suficiente:
        st.error(
        "Existem materiais com estoque insuficiente. "
        "A produção não poderá ser finalizada."
    )
