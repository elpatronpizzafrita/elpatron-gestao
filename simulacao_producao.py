import streamlit as st

from database_supabase import conectar_supabase

try:
    cliente = conectar_supabase()

    resposta = (
        cliente.table("ficha_tecnica_itens")
        .select("material_codigo, quantidade, ingrediente_referencia")
        .eq("ficha_tecnica_id", 1)
        .execute()
    )

    st.subheader("Ingredientes cadastrados no Supabase")
    st.dataframe(
        resposta.data,
        use_container_width=True,
        hide_index=True
)

except Exception as erro:
    st.error(f"Erro ao consultar ficha técnica: {erro}")

st.title("🧪 EL PATRÓN — Simulação de Produção")

st.info("Ambiente de testes: nenhuma movimentação de estoque será realizada.")

st.subheader("Frango Cozido e Desfiado")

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

referencias = [
    item for item in resposta.data
    if item["ingrediente_referencia"] is True
]

if len(referencias) != 1:
    st.error("A ficha técnica precisa ter exatamente um ingrediente de referência.")
    st.stop()

quantidade_referencia = float(referencias[0]["quantidade"])

if quantidade_referencia <= 0:
    st.error("A quantidade do ingrediente de referência deve ser maior que zero.")
    st.stop()
    
fator = peso_frango / quantidade_referencia

peso_final = st.number_input(
    "Peso final do frango pronto para uso (kg)",
    min_value=0.0,
    value=0.0,
    step=0.001,
    format="%.3f"
)

if peso_final <= 0:
    st.info("Informe o peso final do frango pronto para uso para calcular o rendimento.")
    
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
    
if peso_final > peso_frango:
    st.warning(
        "O peso final é maior que o peso inicial. "
        "Confira as pesagens e os ingredientes adicionados."
    )

if peso_final > 0 and peso_frango > 0:
    rendimento = (peso_final / peso_frango) * 100
    st.metric("Rendimento real do lote", f"{rendimento:.2f}%")

if peso_final == 0:
    st.info("Informe o peso final para calcular o rendimento.")

st.write("### Ingredientes necessários")

for item in resposta.data:
    codigo = item["material_codigo"]
    quantidade = float(item["quantidade"]) * fator

    material = (
        cliente.table("materiais")
        .select("descricao")
        .eq("codigo", codigo)
        .single()
        .execute()
    )

    descricao = material.data["descricao"]

    if quantidade < 1:
        st.write(f"{descricao}: {quantidade * 1000:.2f} g")
    else:
        st.write(f"{descricao}: {quantidade:.3f} kg")
