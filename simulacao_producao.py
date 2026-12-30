"""Página Streamlit de produção PI — reutiliza a conexão autenticada existente."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import os
import streamlit as st
from database_supabase import conectar_supabase

Q3 = Decimal('0.001')
Q6 = Decimal('0.000001')
Q4 = Decimal('0.0001')
ZERO = Decimal(0)


def dec(x):
    n = Decimal(str(x))
    if not n.is_finite():
        raise ValueError('Valor numérico inválido.')
    return n


def arred(x, unidade):
    return x.quantize(unidade, rounding=ROUND_HALF_UP)


def brl(x, casas=2):
    return ('R$ ' + f'{x:,.{casas}f}'.replace(',', '#').replace('.', ',').replace('#', '.'))


def erro_seguro(exc):
    msg = getattr(exc, 'message', None)
    return str(msg) if msg else 'Não foi possível concluir a operação. Confira a conexão e tente consultar o registro novamente.'


def habilitada():
    if os.getenv('ELPATRON_PI_HABILITAR_CONFIRMACAO', '').strip() == '1':
        return True
    try:
        return st.secrets.get('ELPATRON_PI_HABILITAR_CONFIRMACAO', False) is True
    except Exception:
        return False


def carregar_dados(cliente, usuario_id):
    fichas = cliente.table('fichas_tecnicas').select('id,produto_codigo,versao,quantidade_base,status').eq('status','ativa').order('produto_codigo').execute().data or []
    ordens = cliente.table('ordens_producao').select('id,produto_codigo,ficha_tecnica_id,quantidade_referencia,quantidade_produzida,status,criado_em').eq('usuario_id',usuario_id).eq('status','rascunho').order('id',desc=True).execute().data or []
    codigos = sorted({str(x['produto_codigo']) for x in fichas+ordens})
    produtos = {}
    if codigos:
        rows = cliente.table('materiais').select('codigo,descricao,unidade,ativo,controla_estoque,grupo').in_('codigo',codigos).execute().data or []
        produtos = {str(x['codigo']):x for x in rows}
    fichas = [f for f in fichas if produtos.get(str(f['produto_codigo']),{}).get('grupo')=='180'
              and produtos[str(f['produto_codigo'])].get('ativo') is True
              and produtos[str(f['produto_codigo'])].get('controla_estoque') is True]
    return {int(f['id']):f for f in fichas}, {int(o['id']):o for o in ordens}, produtos


def main():
    st.title('🧪 EL PATRÓN — Produção de PI')
    if habilitada():
        st.warning('Confirmação habilitada: confirmar uma ordem registra movimentações reais no banco conectado.')
    else:
        st.info('Validação da interface: é possível simular e salvar rascunhos. A confirmação de estoque permanece desabilitada.')
    flash = st.session_state.pop('pi_flash',None)
    if flash:
        st.success(flash)
    try:
        cliente=conectar_supabase()
        user=cliente.auth.get_user().user
        if user is None:
            st.error('Entre no sistema para usar a produção.')
            st.stop()
        uid=str(user.id)
        fichas,ordens,produtos=carregar_dados(cliente,uid)
    except Exception as exc:
        st.error(f'Erro ao consultar produção: {erro_seguro(exc)}')
        st.stop()
    if not fichas:
        st.warning('Nenhuma ficha técnica ativa de PI disponível.')
        st.stop()

    def nome_prod(codigo):
        return produtos.get(str(codigo),{}).get('descricao',str(codigo))
    opcoes=[None]+list(ordens)
    if 'pi_ordem_pendente' in st.session_state:
        p=st.session_state.pop('pi_ordem_pendente')
        st.session_state['pi_ordem_seletor']=p if p in opcoes else None
    if st.session_state.get('pi_ordem_seletor') not in opcoes:
        st.session_state['pi_ordem_seletor']=None
    ordem_id=st.selectbox('Ordem de produção',opcoes,key='pi_ordem_seletor',
        format_func=lambda x: 'Nova produção' if x is None else f'OP {x} — {nome_prod(ordens[x]["produto_codigo"])}')
    ordem=ordens.get(ordem_id)
    if ordem:
        ficha_id=int(ordem['ficha_tecnica_id'])
        if ficha_id not in fichas:
            st.error('A ficha desta ordem não está ativa ou o produto não está disponível. Não é possível alterá-la ou confirmá-la.')
            st.stop()
        ficha=fichas[ficha_id]
        st.subheader(f'{nome_prod(ficha["produto_codigo"])} — OP {ordem_id}')
    else:
        ficha_id=st.selectbox('Produto / ficha técnica ativa',list(fichas),key='pi_ficha_nova',
            format_func=lambda x: f'{nome_prod(fichas[x]["produto_codigo"])} — v{fichas[x]["versao"]}')
        ficha=fichas[ficha_id]
    produto=produtos[str(ficha['produto_codigo'])]
    unidade_pi=produto['unidade']
    chave=f'pi_{ordem_id or "nova"}_{ficha_id}'
    try:
        itens=cliente.table('ficha_tecnica_itens').select('material_codigo,quantidade,ingrediente_referencia,tipo_consumo').eq('ficha_tecnica_id',ficha_id).execute().data or []
        if not itens:
            raise ValueError('Ficha sem materiais.')
        codigos=[str(i['material_codigo']) for i in itens]
        mats=cliente.table('materiais').select('codigo,descricao,unidade,ativo,controla_estoque').in_('codigo',codigos).execute().data or []
        materiais={str(m['codigo']):m for m in mats}
        salvos={}
        if ordem:
            data=cliente.table('ordem_producao_itens').select('material_codigo,quantidade').eq('ordem_producao_id',ordem_id).execute().data or []
            salvos={str(i['material_codigo']):dec(i['quantidade']) for i in data}
        referencias=[i for i in itens if i['ingrediente_referencia'] is True]
        base=dec(ficha['quantidade_base'])
        if len(referencias)!=1 or base<=0 or dec(referencias[0]['quantidade'])!=base or referencias[0]['tipo_consumo']!='proporcional':
            raise ValueError('Ingrediente de referência incompatível com a ficha.')
        if any(c not in materiais or materiais[c].get('ativo') is not True or materiais[c].get('controla_estoque') is not True for c in codigos):
            raise ValueError('Material inexistente, inativo ou sem controle de estoque.')
    except Exception as exc:
        st.error(f'Não foi possível carregar a composição: {erro_seguro(exc) if not isinstance(exc,ValueError) else str(exc)}')
        st.stop()
    ref=referencias[0]; mat_ref=materiais[str(ref['material_codigo'])]
    a,b=st.columns(2)
    q_ref=arred(dec(a.number_input(f'Quantidade de {mat_ref["descricao"]} ({mat_ref["unidade"]})',min_value=0.0,value=float(dec(ordem['quantidade_referencia']) if ordem and ordem['quantidade_referencia'] is not None else base),step=0.001,format='%.3f',key=chave+'_ref')),Q3)
    q_prod=arred(dec(b.number_input(f'Quantidade final produzida ({unidade_pi})',min_value=0.0,value=float(dec(ordem['quantidade_produzida']) if ordem and ordem['quantidade_produzida'] is not None else ZERO),step=0.001,format='%.3f',key=chave+'_prod')),Q3)
    if q_ref<=0:
        st.error('Informe uma quantidade de referência maior que zero.')
        st.stop()
    final=q_prod if q_prod>0 else None
    if final is not None and unidade_pi==mat_ref['unidade']:
        x,y=st.columns(2)
        x.metric('Rendimento real do lote',f'{final/q_ref*100:.2f}%')
        dif=q_ref-final
        rotulo = ('Perda líquida de massa' if dif>=0 else 'Ganho líquido de massa') if unidade_pi in ('kg','g') else ('Redução de quantidade' if dif>=0 else 'Aumento de quantidade')
        y.metric(rotulo,f'{abs(dif):.3f} {unidade_pi}')
        if final>q_ref:
            st.warning('A quantidade final supera a referência. Confira as pesagens e os ingredientes adicionados.')
    elif final is None:
        st.caption('O peso final pode ser informado depois de concluir a produção.')

    st.subheader('Materiais e consumos')
    variaveis={}; quantidades={}; valido=True
    for i in sorted(itens,key=lambda x:(not x['ingrediente_referencia'],str(x['material_codigo']))):
        c=str(i['material_codigo']); m=materiais[c]; tipo=i['tipo_consumo']; q_base=dec(i['quantidade'])
        if tipo=='variavel':
            inicial=salvos.get(c,q_base)
            if m['unidade']=='un' and inicial==inicial.to_integral_value():
                q=dec(st.number_input(f'{m["descricao"]} ({m["unidade"]})',min_value=0,value=int(inicial),step=1,key=chave+'_var_'+c))
            else:
                q=arred(dec(st.number_input(f'{m["descricao"]} ({m["unidade"]})',min_value=0.0,value=float(inicial),step=0.001,format='%.6f',key=chave+'_var_'+c)),Q6)
            variaveis[c]=int(q) if q==q.to_integral_value() else float(q)
        elif tipo=='proporcional':
            q=arred(q_base*q_ref/base,Q6)
        elif tipo=='fixo':
            q=arred(q_base,Q6)
        else:
            st.error(f'Tipo de consumo inválido para {m["descricao"]}.'); valido=False;continue
        if tipo!='variavel' and q<=0:
            st.error(f'Quantidade insuficiente para o material obrigatório {m["descricao"]}.'); valido=False
        quantidades[c]=q
    custos={}; custo_ok=True
    try:
        resposta=cliente.rpc('consultar_custo_medio_estoque').execute().data or []
        custos={str(x['material_codigo']):x for x in resposta}
    except Exception as exc:
        st.warning(f'Não foi possível consultar custos e estoque: {erro_seguro(exc)}'); custo_ok=False
    dados=[]; custo_total=ZERO; estoque_ok=True
    for c,q in quantidades.items():
        m=materiais[c]; info=custos.get(c); saldo=None; custo=None; subtotal=None
        if info is not None:
            try:
                saldo=dec(info['saldo']); custo=arred(dec(info['custo_medio']),Q4)
                if custo<0: raise ValueError('Custo negativo.')
            except (ValueError,InvalidOperation,TypeError):
                saldo=None;custo=None
        if q==0:
            subtotal=ZERO; situacao='Não consumido';custo=None
        elif saldo is None or custo is None:
            estoque_ok=False;custo_ok=False;situacao='Sem dados de estoque'
        else:
            subtotal=q*custo;custo_total+=subtotal
            if q>saldo: estoque_ok=False;situacao='Estoque insuficiente'
            else: situacao='Disponível'
        dados.append({'Material':m['descricao'],'Quantidade':float(q),'Unidade':m['unidade'],'Saldo':float(saldo) if saldo is not None else None,
            'Custo médio (R$)':float(custo) if custo is not None else None,'Custo estimado (R$)':float(arred(subtotal,Q4)) if subtotal is not None else None,'Situação':situacao})
    st.dataframe(dados,use_container_width=True,hide_index=True)
    st.subheader('Custo estimado')
    if custo_ok:
        total=arred(custo_total,Q4)
        x,y=st.columns(2); x.metric('Custo do lote',brl(total))
        y.metric(f'Custo por {unidade_pi}',brl(arred(total/final,Q4),4) if final else '—')
    else:
        st.warning('Custo estimado indisponível: falta informação válida em pelo menos um material consumido.')
    if not estoque_ok:
        st.warning('O rascunho pode ser salvo, mas há materiais sem estoque suficiente ou sem dados válidos.')
    st.caption('Os saldos e custos definitivos são recalculados no banco no momento da confirmação.')

    # Comparar com os valores persistidos para não confirmar uma edição ainda não salva.
    atualizado=bool(ordem and ordem['quantidade_referencia'] is not None and dec(ordem['quantidade_referencia'])==q_ref
                   and (dec(ordem['quantidade_produzida']) if ordem['quantidade_produzida'] is not None else None)==final
                   and salvos==quantidades)
    st.divider()
    if st.button('Salvar rascunho',type='primary',disabled=not valido,key=chave+'_salvar'):
        try:
            r=cliente.rpc('salvar_rascunho_producao',{'p_ficha_tecnica_id':ficha_id,'p_quantidade_referencia':float(q_ref),
                'p_quantidade_produzida':float(final) if final is not None else None,'p_consumos_variaveis':variaveis,'p_ordem_id':ordem_id}).execute().data
            if r is None or isinstance(r,(list,dict,bool)):
                st.warning('A resposta não contém o número da ordem. Consulte os rascunhos antes de repetir o salvamento.')
            else:
                id_salvo=int(r); st.session_state['pi_ordem_pendente']=id_salvo; st.session_state['pi_flash']=f'OP {id_salvo} salva como rascunho. Nenhuma movimentação de estoque realizada.';st.rerun()
        except Exception as exc:
            st.error(f'Não foi possível confirmar o salvamento do rascunho: {erro_seguro(exc)}. Consulte os rascunhos antes de tentar novamente.')
    if ordem and not atualizado:
        st.caption('Salve as alterações antes de confirmar.')
    if habilitada() and atualizado and valido and final is not None and estoque_ok and custo_ok:
        conf=st.checkbox('Conferi as quantidades e autorizo a movimentação de estoque desta ordem.',key=chave+'_autorizar')
        if st.button('Confirmar produção',type='primary',disabled=not conf,key=chave+'_confirmar'):
            try:
                cliente.rpc('confirmar_producao',{'p_ordem_id':ordem_id}).execute()
            except Exception as exc:
                st.error(f'Não foi possível confirmar a produção: {erro_seguro(exc)}. Atualize a página e confira o status antes de repetir.')
            else:
                msg=f'OP {ordem_id} confirmada. Estoque movimentado e custos registrados.'
                try:
                    rs=cliente.table('ordens_producao').select('status,custo_total,custo_unitario').eq('id',ordem_id).execute().data or []
                    if rs and rs[0].get('status')=='confirmada':
                        msg+=f' Custo do lote: {brl(dec(rs[0]["custo_total"]))}. Custo por {unidade_pi}: {brl(dec(rs[0]["custo_unitario"]),4)}.'
                except Exception:
                    msg+=' Consulte o histórico para conferir os custos definitivos.'
                st.session_state['pi_ordem_pendente']=None;st.session_state['pi_flash']=msg;st.rerun()
    elif not habilitada():
        st.button('Confirmar produção',disabled=True,key=chave+'_confirmar_bloqueado')
    else:
        st.button('Confirmar produção',disabled=True,key=chave+'_confirmar_bloqueado')
        st.caption('Para confirmar, salve a ordem completa, informe a quantidade produzida e confira os saldos.')


main()
