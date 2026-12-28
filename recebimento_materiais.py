import streamlit as st
import pandas as pd

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from database_supabase import listar_materiais_teste
from fornecedores_db import listar_fornecedores

from recebimentos_db import (
    criar_recebimento,
    adicionar_item_recebimento,
    listar_recebimentos,
    listar_itens_recebimento,
    obter_recebimento,
    confirmar_recebimento,
    excluir_item_recebimento
)

st.title("📥 Recebimento de Materiais")

if st.session_state.get("sessao_supabase") is None:
    st.warning("Faça login para acessar esta página.")
    st.stop()

aba_novo, aba_historico = st.tabs([
    "Novo recebimento",
    "Histórico"
])

with aba_novo:
    st.subheader("Dados do recebimento")

    fornecedores = listar_fornecedores(apenas_ativos=True)

    if not fornecedores:
        st.warning(
            "Cadastre um fornecedor antes de iniciar."
        )
        st.stop()

    mapa_fornecedores = {
        f["id"]: f["nome"] for f in fornecedores
    }

    fornecedor_id = st.selectbox(
        "Fornecedor",
        options=list(mapa_fornecedores),
        format_func=lambda x: mapa_fornecedores[x]
    )
    data_recebimento = st.date_input(
        "Data do recebimento",
        value=date.today()
    )
    numero_documento = st.text_input(
        "Número da nota ou comprovante (opcional)"
    )
    frete_total = st.number_input(
        "Frete total da compra (R$)",
        min_value=0.0,
        value=0.0,
        step=0.01,
        format="%.2f"
    )
    observacoes = st.text_area(
        "Observações (opcional)"
    )

    if st.button(
        "Criar recebimento",
        type="primary",
    ):  
        try:
            recebimento = criar_recebimento(
                fornecedor_id,
                data_recebimento,
                numero_documento,
                observacoes,
                frete_total=frete_total,
            )
    
            st.session_state["recebimento_atual"] = (
                recebimento["id"]
            )
    
            st.success(
                f"Recebimento nº {recebimento['id']} "
                "criado como rascunho."
            )
    
        except Exception as erro:
            st.error(f"Erro ao criar: {erro}")
    recebimento_id = st.session_state.get(
        "recebimento_atual"
    )

    if recebimento_id:
        st.divider()
        st.subheader(
            f"Itens do recebimento nº {recebimento_id}"
        )

        materiais = listar_materiais_teste()
        materiais = [
            m for m in materiais if m["ativo"]
        ]

        mapa_materiais = {
            m["codigo"]: m for m in materiais
        }

        status_atual = obter_recebimento(recebimento_id)["status"]
        if status_atual != "rascunho":
            st.info("Recebimento confirmado: inclusão de materiais bloqueada.")
        elif not mapa_materiais:
            st.warning("Nenhum material ativo cadastrado.")
        else:
            
            codigo = st.selectbox(
                "Material",
                options=list(mapa_materiais),
                format_func=lambda x: (
                    f"{x} — {mapa_materiais[x]['descricao']}"
                ),
                key="material_recebimento"
            )

            unidade = mapa_materiais[codigo]["unidade"]

            st.caption(
                f"Unidade cadastrada: {unidade}"
            )

            with st.form("adicionar_item"):
                quantidade = st.number_input(
                    f"Quantidade ({unidade})",
                    min_value=0.001,
                    value=1.0,
                    step=0.001,
                    format="%.3f"
                )
                
                valor_total = st.number_input(
                    "Valor total do material (R$)",
                    min_value=0.0,
                    value=0.0,
                    step=0.01,
                    format="%.2f"
                )

                lote = st.text_input("Lote (opcional)")

                informar_validade = st.checkbox(
                    "Informar validade"
                )

                validade = (
                    st.date_input("Validade")
                    if informar_validade else None
                )

                observacoes_item = st.text_area(
                    "Observações do item"
                )
            
                adicionar = st.form_submit_button(
                    "Adicionar material",
                    type="primary"
                )

            if adicionar:
                try:
                    preco_unitario = float(
                        Decimal(str(valor_total)) /
                        Decimal(str(quantidade))
                        
                    )
                    adicionar_item_recebimento(
                        recebimento_id,
                        codigo,
                        quantidade,
                        preco_unitario,
                        lote,
                        validade,
                        observacoes_item
                    )

                    st.success("Material adicionado.")
                    st.rerun()

                except Exception as erro:
                    st.error(
                        f"Erro ao adicionar: {erro}"
                    )

        itens = listar_itens_recebimento(
            recebimento_id
        )        

        if itens:
            tabela = pd.DataFrame(itens)

            recebimento_salvo = obter_recebimento(recebimento_id)

            frete = Decimal(
                str(recebimento_salvo["frete_total"] or 0)
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            # Usa o valor total registrado no Supabase
            valores = [
                Decimal(str(item["valor_total"]))
                for item in itens
            ]

            subtotal = sum(valores, Decimal("0.00"))

            # Rateio proporcional do frete
            rateios = []
            frete_distribuido = Decimal("0.00")

            if subtotal > 0:
                for i, valor in enumerate(valores):
                    if i == len(valores) - 1:
                        parcela = frete - frete_distribuido
                    else:
                        parcela = (
                            frete * valor / subtotal
                        ).quantize(
                            Decimal("0.01"),
                            rounding=ROUND_HALF_UP
                        )
                        frete_distribuido += parcela

                    rateios.append(parcela)
            else:
                rateios = [
                    Decimal("0.00") for _ in valores
                ]

            tabela["Total (R$)"] = [
                float(v) for v in valores
            ]

            tabela["Frete rateado (R$)"] = [
                float(v) for v in rateios
            ]

            tabela["Custo com frete (R$)"] = [
                float(valor + rateio)
                for valor, rateio in zip(valores, rateios)
            ]
             
            st.subheader("Materiais e custos")

            larguras = [1.2, 2, 1.2, 1.5, 1.5, 1.7, 1.7]

            colunas = st.columns(larguras)

            titulos = [
                "Ação",
                "Material",
                "Quantidade",
                "Preço unit.",
                "Total (R$)",
                "Frete (R$)",
                "Custo c/ frete"
            ]

            for coluna, titulo in zip(colunas, titulos):
                coluna.markdown(f"**{titulo}**")

            st.divider()

            for indice, item in enumerate(itens):
                item_id = item["id"]

                colunas = st.columns(larguras)

                if recebimento_salvo["status"] == "rascunho":
                    with colunas[0]:
                        if st.button(
                            "Excluir",
                            key=f"excluir_item_{item_id}"
                        ):
                            st.session_state[
                                "item_pendente_exclusao"
                            ] = item_id
                            st.rerun()
                else:
                    colunas[0].write("—")

                colunas[1].write(item["material_codigo"])
                colunas[2].write(
                    f"{float(item['quantidade']):.3f}"
                )
                colunas[3].write(
                    f"{float(item['preco_unitario']):.4f}"
                )
                colunas[4].write(
                    f"{float(item['valor_total']):.2f}"
                )
                colunas[5].write(
                    f"{float(rateios[indice]):.2f}"
                )
                colunas[6].write(
                    f"{float(valores[indice] + rateios[indice]):.2f}"
                )

                if (
                    recebimento_salvo["status"] == "rascunho"
                    and st.session_state.get(
                        "item_pendente_exclusao"
                    ) == item_id
                ):
                    st.warning(
                        f"Confirma a exclusão do material "
                        f"{item['material_codigo']}?"
                    )

                    col_sim, col_nao = st.columns(2)

                    with col_sim:
                        if st.button(
                            "Sim, excluir",
                            key=f"confirmar_exclusao_{item_id}"
                        ):
                            try:
                                excluir_item_recebimento(item_id)

                                st.session_state.pop(
                                    "item_pendente_exclusao", None
                                )
                                st.session_state.pop(
                                    f"conferencia_{recebimento_id}",
                                    None
                                )

                                st.rerun()

                            except Exception as erro:
                                st.error(
                                    f"Erro ao excluir: {erro}"
                                )

                    with col_nao:
                        if st.button(
                            "Cancelar",
                            key=f"cancelar_exclusao_{item_id}"
                        ):
                            st.session_state.pop(
                                "item_pendente_exclusao", None
                            )
                            st.rerun()

                st.divider()
            
            st.subheader("Resumo financeiro")

            total_geral = subtotal + frete

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Subtotal dos materiais",
                f"R$ {subtotal:,.2f}"
            )

            col2.metric(
                "Frete",
                f"R$ {frete:,.2f}"
            )

            col3.metric(
                "Total geral",
                f"R$ {total_geral:,.2f}"
            )

        recebimento_status = obter_recebimento(recebimento_id)["status"]

        if recebimento_status == "rascunho":
            st.info("Confira os materiais, quantidades, preços e frete antes de confirmar.")

            if itens:
                conferencia = st.checkbox(
                    "Conferi os materiais, quantidades, preços e frete deste recebimento.",
                    key=f"conferencia_{recebimento_id}"
                )

                if st.button(
                    "Confirmar recebimento",
                    type="primary",
                    disabled=not conferencia,
                    key=f"confirmar_{recebimento_id}"
                ):
                    try:
                        confirmar_recebimento(recebimento_id)
                        st.session_state["recebimento_atual"] = None
                        st.session_state["recebimento_confirmado"] = recebimento_id
                        st.rerun()
                    except Exception as erro:
                        st.error(f"Não foi possível confirmar: {erro}")
            else:
                st.warning("Adicione pelo menos um material antes de confirmar.")
        else:
            st.success("Este recebimento já está confirmado.")

    confirmado_agora = st.session_state.pop("recebimento_confirmado", None)
    if confirmado_agora is not None:
        st.success(
            f"Recebimento nº {confirmado_agora} confirmado! "
            "Entradas de estoque registradas."
        )

with aba_historico:
    materiais_historico = listar_materiais_teste()

    mapa_materiais = {
        str(material["codigo"]): material["descricao"]
        for material in materiais_historico
    }
    st.subheader("Histórico de recebimentos")

    recebimentos = listar_recebimentos()

    # Relaciona o ID do fornecedor ao nome cadastrado
    fornecedores_historico = listar_fornecedores(apenas_ativos=False)

    mapa_fornecedores = {
        str(f["id"]): (
            f.get("nome_fantasia")
            or f.get("nome")
            or f"Fornecedor {f['id']}"
        )
        for f in fornecedores_historico
    }

    if not recebimentos:
        st.info("Nenhum recebimento registrado.")

    else:
        # Monta uma tabela resumida e organizada
        linhas_historico = []

        for r in recebimentos:
            linhas_historico.append({
                "Nº": r.get("id"),
                "Data": r.get("data_recebimento"),
                "Fornecedor": mapa_fornecedores.get(
                    str(r.get("fornecedor_id")),
                    f"Fornecedor {r.get('fornecedor_id')}"
                ),
                "NF / Documento": r.get("numero_documento") or "—",
                "Frete (R$)": float(r.get("frete_total") or 0),
                "Status": r.get("status", "—").capitalize()
            })

        st.dataframe(
            pd.DataFrame(linhas_historico),
            hide_index=True,
            use_container_width=True,
            column_config={
                "Nº": st.column_config.NumberColumn(
                    "Nº", format="%d"
                ),
                "Frete (R$)": st.column_config.NumberColumn(
                    "Frete (R$)", format="R$ %.2f"
                )
            }
        )

        st.divider()
        st.subheader("Consultar recebimento")

        mapa_recebimentos = {
            r["id"]: r for r in recebimentos
        }

        recebimento_selecionado = st.selectbox(
            "Selecione o recebimento",
            options=list(mapa_recebimentos),
            format_func=lambda x: (
                f"Nº {x} — "
                f"{mapa_recebimentos[x].get('data_recebimento', '—')} "
                f"— {mapa_recebimentos[x].get('status', '—')}"
            )
        )

        if recebimento_selecionado is not None:
            recebimento = mapa_recebimentos[
                recebimento_selecionado
            ]

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Recebimento",
                f"Nº {recebimento_selecionado}"
            )
            col2.metric(
                "Frete",
                f"R$ {float(recebimento.get('frete_total') or 0):.2f}"
            )
            col3.metric(
                "Status",
                str(recebimento.get("status", "—")).capitalize()
            )

            st.subheader("Materiais recebidos")

            itens_historico = listar_itens_recebimento(
                recebimento_selecionado
            )

            if itens_historico:
                linhas_itens = []

                for item in itens_historico:
                    linhas_itens.append({
                        "Código": item.get("material_codigo"),
                        "Descrição": mapa_materiais.get(
                            str(item.get("material_codigo")),
                            "Material não encontrado"
                        ),
                        "Quantidade": float(
                            item.get("quantidade") or 0
                        ),
                        "Preço unit. (R$)": float(
                            item.get("preco_unitario") or 0
                        ),
                        "Total (R$)": float(
                            item.get("valor_total") or 0
                        )
                    })

                st.dataframe(
                    pd.DataFrame(linhas_itens),
                    hide_index=True,
                    use_container_width=True,
                    column_config={
                        "Quantidade": st.column_config.NumberColumn(
                            "Quantidade", format="%.3f"
                        ),
                        "Preço unit. (R$)": st.column_config.NumberColumn(
                            "Preço unit. (R$)", format="R$ %.4f"
                        ),
                        "Total (R$)": st.column_config.NumberColumn(
                            "Total (R$)", format="R$ %.2f"
                        )
                    }
                )

                subtotal = sum(
                    float(item.get("valor_total") or 0)
                    for item in itens_historico
                )

                frete = float(
                    recebimento.get("frete_total") or 0
                )

                st.metric(
                    "Total do recebimento (materiais + frete)",
                    f"R$ {subtotal + frete:.2f}"
                )

            else:
                st.info(
                    "Este recebimento ainda não possui itens."
                )

            if recebimento["status"] == "rascunho":
                st.info(
                    "Recebimento em rascunho. Para confirmar, "
                    "utilize a aba Novo recebimento."
                )
            else:
                st.success(
                    "Recebimento confirmado. "
                    "Histórico disponível para consulta."
                )
