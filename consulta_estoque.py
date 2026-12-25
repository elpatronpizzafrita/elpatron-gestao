import streamlit as st
import pandas as pd

from estoque_db import consultar_saldos_estoque
from database_supabase import listar_materiais_teste

st.title("📦 Consulta de Estoque")

try:
    saldos = consultar_saldos_estoque()
    materiais = listar_materiais_teste()

    if not saldos:
        st.info("Nenhuma movimentação de estoque registrada.")
    else:
        df_saldos = pd.DataFrame(saldos)
        df_materiais = pd.DataFrame(materiais)

        if not df_materiais.empty:
            df_materiais["codigo"] = df_materiais["codigo"].astype(str)
            df_saldos["material_codigo"] = (
                df_saldos["material_codigo"].astype(str)
            )

            df = df_saldos.merge(
                df_materiais[
                    ["codigo", "descricao", "unidade"]
                ],
                left_on="material_codigo",
                right_on="codigo",
                how="left"
            )
        else:
            df = df_saldos.copy()
            df["descricao"] = "Não encontrada"
            df["unidade"] = ""

        df = df.rename(
            columns={
                "material_codigo": "Código",
                "descricao": "Descrição",
                "unidade": "Unidade",
                "saldo": "Saldo"
            }
        )

        st.dataframe(
            df[["Código", "Descrição", "Unidade", "Saldo"]],
            hide_index=True,
            use_container_width=True
        )

except Exception as erro:
    st.error(f"Erro ao consultar estoque: {erro}")

