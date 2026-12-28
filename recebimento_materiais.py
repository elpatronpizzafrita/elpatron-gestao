            options=list(mapa_recebimentos),
            format_func=lambda x: (
                f"Nº {x} — "
                f"{mapa_recebimentos[x]['data_recebimento']} "
                f"— {mapa_recebimentos[x]['status']}"
            )
        )

        if recebimento_selecionado:
            recebimento = mapa_recebimentos[
                recebimento_selecionado
            ]

            st.write(
                f"**Status:** {recebimento['status']}"
            )

            itens_historico = listar_itens_recebimento(
                recebimento_selecionado
            )

            if itens_historico:
                st.dataframe(
                    pd.DataFrame(itens_historico),
                    hide_index=True,
                    use_container_width=True
                )
            else:
                st.info(
                    "Este recebimento ainda não possui itens."
                )
            if recebimento["status"] == "rascunho":
                st.info(
                    "Recebimento em rascunho. Para confirmar, "
                    "utilize a aba Novo recebimento enquanto estiver trabalhando nele."
                )
            else:
                st.success("Recebimento confirmado. Histórico disponível para consulta.")
