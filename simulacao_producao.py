import streamlit as st

st.title("🧪 EL PATRÓN — Simulação de Produção")

st.info("Ambiente de testes: nenhuma movimentação de estoque será realizada.")

st.subheader("Frango Cozido e Desfiado")

peso_frango = st.number_input(
    "Peso real do frango (kg)",
    min_value=0.001,
    value=2.000,
    step=0.050,
    format="%.3f"
)

fator = peso_frango / 2.000

st.write("### Ingredientes necessários")

st.write(f"Frango in natura: {peso_frango:.3f} kg")
st.write(f"Sal: {0.010 * fator:.4f} kg")
st.write(f"Páprica defumada: {0.003 * fator:.4f} kg")
st.write(f"Colorau: {0.050 * fator:.4f} kg")
