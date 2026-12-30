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


def numero(x, casas=3):
    if x is None:
        return '—'
    return f'{dec(x):,.{casas}f}'.replace(',', '#').replace('.', ',').replace('#', '.')


def data_br(x):
    if not x:
        return '—'
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return datetime.fromisoformat(x.replace('Z','+00:00')).astimezone(ZoneInfo('America/Sao_Paulo')).strftime('%d/%m/%Y %H:%M:%S')
    except Exception:
        return str(x)


def historico(cliente, uid):
    st.subheader('Histórico de ordens de produção')
    situacoes={'Todos':None,'Rascunhos':'rascunho','Confirmadas':'confirmada','Canceladas':'cancelada'}
    a,b=st.columns(2)
    filtro=a.selectbox('Situação',list(situacoes),key='pi_hist_filtro')
    pagina=int(b.number_input('Página (até 50 ordens)',min_value=1,value=1,step=1,key='pi_hist_pagina'))
    try:
        consulta=cliente.table('ordens_producao').select(
            'id,produto_codigo,ficha_tecnica_id,quantidade_referencia,quantidade_produzida,status,criado_em,confirmado_em,cancelado_em,motivo_cancelamento,custo_total,custo_unitario'
        ).eq('usuario_id',uid)
        if situacoes[filtro]:
            consulta=consulta.eq('status',situacoes[filtro])
        ordens=consulta.order('id',desc=True).range((pagina-1)*50,pagina*50-1).execute().data or []
        if not ordens:
            st.info('Nenhuma ordem nesta página.')
            return
        codigos=sorted({str(o['produto_codigo']) for o in ordens})
        produtos={str(m['codigo']):m for m in cliente.table('materiais').select('codigo,descricao,unidade').in_('codigo',codigos).execute().data or []}
        nomes={'rascunho':'Rascunho','confirmada':'Confirmada','cancelada':'Cancelada'}
        def nome(o):
            return produtos.get(str(o['produto_codigo']),{}).get('descricao',str(o['produto_codigo']))
        dados=[{'OP':o['id'],'Produto':nome(o),'Status':nomes.get(o['status'],o['status']),
                'Criada em':data_br(o['criado_em']),'Produção':numero(o['quantidade_produzida']),
                'Unidade':produtos.get(str(o['produto_codigo']),{}).get('unidade','—'),
                'Custo total':brl(dec(o['custo_total']),4) if o['custo_total'] is not None else '—'}
               for o in ordens]
        st.dataframe(dados,width='stretch',hide_index=True)
        por_id={int(o['id']):o for o in ordens}
        escolhido=st.selectbox('Consultar ordem',list(por_id),format_func=lambda id_:f'OP {id_} — {nome(por_id[id_])}',key='pi_hist_ordem')
        o=por_id[escolhido]
        st.subheader(f'OP {escolhido} — {nome(o)}')
        st.write(f"Status: **{nomes.get(o['status'],o['status'])}**")
        st.caption(f"Ficha técnica {o['ficha_tecnica_id']} | Criada em {data_br(o['criado_em'])}")
        a,b,c=st.columns(3)
        a.metric('Quantidade de referência',numero(o['quantidade_referencia']))
        b.metric('Quantidade produzida',numero(o['quantidade_produzida']))
        c.metric('Custo do lote',brl(dec(o['custo_total']),4) if o['custo_total'] is not None else '—')
        if o['status']=='confirmada':
            st.caption(f"Confirmada em {data_br(o['confirmado_em'])} | Custo por unidade: {brl(dec(o['custo_unitario']),4) if o['custo_unitario'] is not None else '—'}")
        if o['status']=='cancelada':
            st.write(f"Cancelada em: {data_br(o['cancelado_em'])}")
            st.write(f"Motivo: {o['motivo_cancelamento'] or 'Não registrado'}")
        itens=cliente.table('ordem_producao_itens').select('material_codigo,quantidade,custo_unitario').eq('ordem_producao_id',escolhido).order('material_codigo').execute().data or []
        if itens:
            codigos=[str(i['material_codigo']) for i in itens]
            mats={str(m['codigo']):m for m in cliente.table('materiais').select('codigo,descricao,unidade').in_('codigo',codigos).execute().data or []}
            detalhes=[]
            for i in itens:
                m=mats.get(str(i['material_codigo']),{})
                q=dec(i['quantidade'])
                cu=dec(i['custo_unitario']) if i['custo_unitario'] is not None else None
                detalhes.append({'Material':m.get('descricao',i['material_codigo']),
                    'Quantidade':numero(q,0 if m.get('unidade')=='un' and q==q.to_integral_value() else 6),
                    'Unidade':m.get('unidade','—'),'Custo unitário':brl(cu,4) if cu is not None else '—',
                    'Custo apropriado':brl(arred(q*cu,Q4),4) if cu is not None else ('R$ 0,0000' if o['status']=='confirmada' and q==0 else '—')})
            st.dataframe(detalhes,width='stretch',hide_index=True)
        else:
            st.info('Nenhum material cadastrado nesta OP.')
    except Exception as exc:
        st.error(f'Não foi possível consultar o histórico: {erro_seguro(exc)}')
        return

    if o['status']=='rascunho':
        with st.expander('Cancelar rascunho'):
            st.warning('O cancelamento preserva a OP e seus itens. Não movimenta estoque e não pode ser desfeito.')
            with st.form(f'pi_cancelar_form_{escolhido}'):
                motivo=st.text_area('Motivo do cancelamento',max_chars=300)
                autoriza=st.checkbox('Autorizo o cancelamento definitivo deste rascunho.')
                cancelar=st.form_submit_button('Cancelar ordem')
            if cancelar:
                if not autoriza or not motivo.strip():
                    st.error('Informe o motivo e autorize o cancelamento.')
                else:
                    try:
                        cliente.rpc('cancelar_rascunho_producao',{'p_ordem_id':escolhido,'p_motivo':motivo.strip()}).execute()
                    except Exception as exc:
                        st.error(f'Não foi possível cancelar: {erro_seguro(exc)}. Consulte o status antes de tentar novamente.')
                    else:
                        st.session_state['pi_flash']=f'OP {escolhido} cancelada. Nenhuma movimentação de estoque realizada.'
                        st.rerun()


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
    except Exception as exc:
        st.error(f'Erro ao consultar produção: {erro_seguro(exc)}')
        st.stop()
    aba=st.radio('Área', ['Produção','Histórico'], horizontal=True, label_visibility='collapsed',key='pi_area')
    if aba=='Histórico':
        historico(cliente,uid)
        return
    try:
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
        x.metric('Rendimento sobre a referência',numero(final/q_ref*100,2)+'%')
        dif=q_ref-final
        rotulo = 'Redução em relação à referência' if dif>=0 else 'Aumento em relação à referência'
        y.metric(rotulo,f'{numero(abs(dif))} {unidade_pi}')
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
        casas=0 if m['unidade']=='un' and q==q.to_integral_value() else 6
        dados.append({'Material':m['descricao'],'Quantidade':numero(q,casas),'Unidade':m['unidade'],
            'Saldo':numero(saldo,0 if saldo is not None and m['unidade']=='un' and saldo==saldo.to_integral_value() else 6),
            'Custo médio (R$)':numero(custo,4),'Custo estimado (R$)':numero(arred(subtotal,Q4),4) if subtotal is not None else '—','Situação':situacao})
    st.dataframe(dados,width="stretch",hide_index=True)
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
                cliente.rpc('confirmar_producao_conferida',{'p_ordem_id':ordem_id,
                    'p_quantidade_referencia':float(q_ref),'p_quantidade_produzida':float(final),
                    'p_consumos':{c:float(q) for c,q in quantidades.items()}}).execute()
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
