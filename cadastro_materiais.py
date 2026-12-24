import streamlit as st
from auth import autenticar
from database_supabase import (
    listar_materiais_teste,
    cadastrar_material_teste,
    atualizar_material,
    listar_centros_custo,
    cadastrar_centro_custo,
    atualizar_centro_custo,
    listar_categorias_gasto,
)
import pandas as pd
from config import GROUPS

st.title('📦 EL PATRÓN — Cadastro de Materiais e Produtos')
st.caption("Versão 0.2 · ambiente de testes · banco de dados PostgreSQL (Supabase)")

abas = st.tabs([
    'Novo cadastro',
    'Consultar',
    'Editar / Inativar',
    'Centros de custo'
])
nomes = {k: f'{k} — {v[0]}' for k, v in GROUPS.items()}

with abas[0]:
    with st.container():
        grupo = st.selectbox('Grupo', list(GROUPS), format_func=lambda k: nomes[k])
        descricao = st.text_input('Descrição do item')
        unidade = st.selectbox('Unidade', ['kg', 'g', 'L', 'mL', 'un', 'cx', 'pct', 'm', 'm²', 'serviço', 'mês'])

        grupos_com_estoque = ('010', '020', '040', '180')

        controla_estoque = st.checkbox(
            "Controlar estoque deste material",
            value=str(grupo).strip() in grupos_com_estoque,
            key=f"controla_estoque_{grupo}",
            help=(
                "Quando ativado, o material poderá gerar entradas "
                "e saídas de estoque. Quando desativado, suas compras "
                "continuarão registradas sem movimentar o saldo físico."
            )

        )
            
        centros = listar_centros_custo()
        centros_ativos = [c for c in centros if c["ativo"]]

        opcoes_centros = {"": "Não definido"}
        opcoes_centros.update({
            c["descricao"]: f'{c["codigo"]} — {c["descricao"]}'
            for c in centros_ativos
        })

        categoria_gasto = None
        
        if str(grupo).strip() == "140":            
            categorias = listar_categorias_gasto()

            nomes_categorias = [
                item["nome"] for item in categorias
            ]

            categoria_gasto = st.selectbox(
                "Categoria de gasto",
                options=nomes_categorias
            )

            centro = st.selectbox(
                "Centro de custo",
                options=list(opcoes_centros.keys()),
                    format_func=lambda x: opcoes_centros[x]
            )
        else:
                categoria_gasto = None
                centro = ""
                st.caption(
                    "Centro de custo não aplicável neste cadastro. "
                    "O custo será apropriado pela ficha técnica ou movimentação."
                )
        enviar = st.button(
                'Salvar e gerar código',
                type='primary'
        )
        
    if enviar:
        try:            
            codigo = cadastrar_material_teste(
                grupo,
                descricao,
                unidade,
                centro,
                categoria_gasto=categoria_gasto,
                controle_estoque=controla_estoque
            )
            st.success(f'Item cadastrado. Código gerado: {codigo}'
            )
        except ValueError as erro:
            st.error(str(erro))

with abas[1]:
    pesquisa = st.text_input('Buscar por código ou descrição')
    filtro = st.selectbox('Filtrar grupo', ['Todos', *GROUPS], format_func=lambda k: 'Todos' if k == 'Todos' else nomes[k])
    inativos = st.checkbox('Incluir inativos', value=False)
    dados = listar_materiais_teste()
    dados = [
    item for item in dados
    if (filtro == 'Todos' or item['grupo'] == filtro)
    and (inativos or item['ativo'])
    and (
        not pesquisa.strip()
        or pesquisa.strip().lower() in item['descricao'].lower()
        or pesquisa.strip() in item['codigo']
    )
]
    if dados:
        st.dataframe(pd.DataFrame(dados).rename(columns={
            'codigo':'Código', 'descricao':'Descrição', 'grupo':'Grupo',
            'categoria':'Categoria', 'unidade':'Unidade',
            'centro_custo':'Centro de custo', 'ativo':'Ativo'
        }), hide_index=True, use_container_width=True)
    else:
        st.info('Nenhum item encontrado.')

with abas[2]:
    itens = listar_materiais_teste()
    if not itens:
        st.info('Cadastre um item primeiro.')
    else:
        por_codigo = {x['codigo']: x for x in itens}
        codigo = st.selectbox('Selecione o item', list(por_codigo),
                              format_func=lambda k: f"{k} — {por_codigo[k]['descricao']}")
        item = por_codigo[codigo]
        st.caption(f"Grupo: {nomes[item['grupo']]} · Código imutável: {codigo}")
        with st.form(f'editar_{codigo}'):
            descricao = st.text_input('Descrição', value=item['descricao'])
            unidade = st.text_input('Unidade', value=item['unidade'])
            centro = st.text_input('Centro de custo', value=item['centro_custo'] or '')
            ativo = st.checkbox(
                'Item ativo',
                value=bool(item['ativo'])
            )

            controla_estoque_edicao = st.checkbox(
                'Controlar estoque deste material',
                value=bool(item.get('controla_estoque')),
                help=(
                    'Quando ativado, o material terá suas entradas '
                    'e saídas registradas no controle de estoque.'
                )
            )

            salvar = st.form_submit_button(
                'Salvar alterações',
                type='primary'
            )
        if salvar:
            try:
                atualizar_material(
                    codigo,
                    descricao,
                    unidade,
                    centro,
                    ativo,
                    controla_estoque_edicao
                )
                st.success('Alterações salvas. Atualize a consulta para conferir.')
            except ValueError as erro:
                st.error(str(erro))

with abas[3]:
    st.subheader("Centros de custo")

    with st.form("novo_centro_custo", clear_on_submit=True):
        descricao_cc = st.text_input(
            "Descrição do centro de custo",
            placeholder="Ex.: Cozinha"
        )

        salvar_cc = st.form_submit_button(
            "Cadastrar centro de custo",
            type="primary"
        )

    if salvar_cc:
        try:
            codigo_cc = cadastrar_centro_custo(descricao_cc)
            st.success(
                f"Centro de custo cadastrado! Código: {codigo_cc}"
            )
        except Exception as erro:
            st.error(f"Erro ao cadastrar: {erro}")

    st.divider()
    st.subheader("Centros de custo cadastrados")

    try:
        centros = listar_centros_custo()

        if centros:
            tabela_cc = pd.DataFrame(centros)

            tabela_cc = tabela_cc.rename(columns={
                "codigo": "Código",
                "descricao": "Descrição",
                "ativo": "Ativo"
            })

            st.dataframe(
                tabela_cc[["Código", "Descrição", "Ativo"]],
                hide_index=True,
                use_container_width=True
            )
        else:
            st.info("Nenhum centro de custo cadastrado.")

    except Exception as erro:
        st.error(f"Erro ao consultar centros de custo: {erro}")

    st.divider()
    st.subheader("Editar / Inativar centro de custo")

    try:
        centros_edicao = listar_centros_custo()

        if centros_edicao:
            por_codigo_cc = {
                item["codigo"]: item
                for item in centros_edicao
            }

            codigo_cc_edicao = st.selectbox(
                "Selecione o centro de custo",
                list(por_codigo_cc),
                format_func=lambda k: (
                    f"{k} — {por_codigo_cc[k]['descricao']}"
                )
            )

            item_cc = por_codigo_cc[codigo_cc_edicao]

            with st.form(f"editar_cc_{codigo_cc_edicao}"):
                descricao_edicao = st.text_input(
                    "Descrição",
                    value=item_cc["descricao"]
                )

                ativo_edicao = st.checkbox(
                    "Centro de custo ativo",
                    value=bool(item_cc["ativo"])
                )

                salvar_edicao = st.form_submit_button(
                    "Salvar alterações",
                    type="primary"
                )

            if salvar_edicao:
                atualizar_centro_custo(
                    codigo_cc_edicao,
                    descricao_edicao,
                    ativo_edicao
                )
                st.success("Centro de custo atualizado.")
                st.rerun()

    except Exception as erro:
        st.error(f"Erro ao editar centro de custo: {erro}")
