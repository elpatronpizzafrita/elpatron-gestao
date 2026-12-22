import streamlit as st
from auth import autenticar
from database_supabase import listar_materiais_teste, cadastrar_material_teste, atualizar_material
import pandas as pd
from database import GROUPS, initialize, create_item, list_items, update_item

st.set_page_config(page_title='El Patrón | Cadastros', page_icon='📦', layout='wide')
if "sessao_supabase" not in st.session_state:
    st.session_state.sessao_supabase = None

if st.session_state.sessao_supabase is None:
    st.title("🔐 El Patrón — Acesso ao sistema")

    with st.form("login"):
        email = st.text_input("E-mail")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary")

    if entrar:
        try:
            sessao = autenticar(email, senha)
            st.session_state.sessao_supabase = sessao
            st.rerun()
        except Exception as erro:
            st.error("Falha na autenticação. Consulte os logs do aplicativo.")
            print(f"Erro de autenticação: {type(erro).__name__}: {erro}", flush=True)

    st.stop()
initialize()
with st.expander("🧪 Teste de conexão Supabase"):
    if st.button("Cadastrar material de teste"):
        try:
            codigo = cadastrar_material_teste(
                "020",
                "TESTE CADASTRO PELO STREAMLIT",
                "kg",
                "Cozinha"
            )
            st.success(f"Material gravado no Supabase. Código: {codigo}")
        except Exception as erro:
            st.error(f"Falha no cadastro: {type(erro).__name__}")
            st.error(f"Falha na consulta: {type(erro).__name__}")
st.title('📦 EL PATRÓN — Cadastro de Materiais e Produtos')
st.caption('Versão 0.1 · ambiente de testes · dados armazenados localmente em SQLite')

abas = st.tabs(['Novo cadastro', 'Consultar', 'Editar / Inativar'])
nomes = {k: f'{k} — {v[0]}' for k, v in GROUPS.items()}

with abas[0]:
    with st.form('novo', clear_on_submit=True):
        grupo = st.selectbox('Grupo', list(GROUPS), format_func=lambda k: nomes[k])
        descricao = st.text_input('Descrição do item')
        unidade = st.selectbox('Unidade', ['kg', 'g', 'L', 'mL', 'un', 'cx', 'pct', 'm', 'm²', 'serviço', 'mês'])
        centro = st.text_input('Centro de custo (opcional)', placeholder='Ex.: Cozinha')
        enviar = st.form_submit_button('Salvar e gerar código', type='primary')
    if enviar:
        try:
            codigo = cadastrar_material_teste(grupo, descricao, unidade, centro)
            st.success(f'Item cadastrado. Código gerado: {codigo}')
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
            ativo = st.checkbox('Item ativo', value=bool(item['ativo']))
            salvar = st.form_submit_button('Salvar alterações', type='primary')
        if salvar:
            try:
                atualizar_material(codigo, descricao, unidade, centro, ativo)
                st.success('Alterações salvas. Atualize a consulta para conferir.')
            except ValueError as erro:
                st.error(str(erro))

st.divider()
st.warning('Protótipo local: não usar como banco compartilhado na nuvem. Antes de produção, adicionar autenticação, backups, trilha de auditoria e banco centralizado.')
