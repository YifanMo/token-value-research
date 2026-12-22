"""Only Overcall's final OVER output counts. Every VIRTUAL input must come from its own USDG conversion."""
import hashlib,json
from decimal import Decimal as D,localcontext
from pathlib import Path
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T034145Z-38/paths/overcall/'
E='https://robinhoodchain.blockscout.com/'
ONE='0xee8d21c0e5aaa31269867db4e3c66a90c3d5951d'
TWO='0x80e9c33608cdcfc6128b67cff270d8bf4b3a71be'
W='0xc6911796042b15d7fa4f6cde69e245ddcd3d9c31'
RTR='0x89e5db8b5aa49aa85ac63f691524311aeb649eba'
PAYEE='0xd750939b32ebd3736936b6f6cb23df02dea7c1d8'
SINK='0x6c1fec334b2f917bb2a064c8af12975c0d48ed12'
O='0x526b07940694f599aa2e9dbde30540be004ac80e'
GAME='0x1c7dddc2fa9bec0549fcdeabcfebd37452d2cdcb'
U='0x5fc5360d0400a0fd4f2af552add042d716f1d168'
T='0x6245db7f52379bd9757c9ddce6519768ffab3a4f'
def tx(h):return E+'tx/'+h
def check(ok):
    if not ok:raise ValueError('OVER: invalid USDG payment, pool or beneficiary')
@lru_cache(maxsize=1)
def verified():
    root=Path(__file__).resolve().parents[1]/RUN
    up={i['tx']:i for i in records(root,'upstream')}
    return {(i['tx'],i['log']):(i,up[i['tx']]) for i in records(root,'swaps')}
def check_leg(e,l,s):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(s=='OVER' and z and e['kind']=='direct' and e['url']==z[0]['url']==tx(e['id']) and e['block']==int(z[0]['block']) and e['time']==z[0]['utc'])
    check(l==leg(*z))
def leg(z,u):
    check(z['chain']=='4663' and z['kind']=='direct' and z['version']=='OC38-v1')
    check(z['entry']==GAME and z['selector']=='0x7307ef54' and z['payer']==SINK and z['vault']==O and z['recipient']==PAYEE and z['router']==RTR)
    check([z[k]for k in ('role','pool','pool_id','input_token','output_token','input','output','fee_bps')]==['target',TWO,'',W,T,'VIRTUAL','OVER','30'])
    check([u[k]for k in ('role','pool','pool_id','input_token','output_token','input','output','fee_bps')]==['upstream',ONE,'',U,W,'USDG','VIRTUAL','30'])
    check(z['first_log']==u['log'] and z['last_log']==z['log'] and z['tx']==u['tx'] and z['hash']==u['hash'])
    indices=[int(z[k]) for k in ('paid1_log','allocation_log','payment_log','bridge_log','first_log','tax_log','receipt_log','last_log','buyback_log')]
    check(indices==sorted(set(indices)))
    check(z['paid_raw']==u['amount_raw'] and u['paid_raw']==z['sold_raw'] and z['asset']=='USDG')
    gross=int(z['amount_raw'])
    check(gross>0 and gross//100==int(z['tax_raw']) and gross-gross//100==int(z['received_raw']))
    with localcontext()as c:
        c.prec=90
        for v,di in ((u,6),(z,18)):
            check(int(v['sync_log'])+1==int(v['log']) and (int(v['previous_block']),int(v['previous_log']))<(int(v['block']),int(v['sync_log'])))
            check(v['pool_url']==E+'address/'+v['pool'] and v['input_decimals']==str(di)and v['output_decimals']=='18')
            a,b,m,n=[int(v[k])for k in ['input_pre','output_pre','input_post','output_post']]
            x=int(v['paid_raw']);y=int(v['amount_raw'])
            check(m-a==x>0 and b-n==y>0 and x*997*b//(a*1000+x*997)==y)
            check(D(v['paid'])*10**di==x and D(v['amount'])*10**18==y)
            p=D(a)*10**(18-di)/b;q=D(m)*10**(18-di)/n
            check(q>p and abs(p-D(v['before']))<D('1e-58')and abs(q-D(v['after']))<D('1e-58')and abs((q/p-1)*100-D(v['move_pct']))<D('1e-58'))
        check(D(z['received'])*10**18==int(z['received_raw'])and D(z['sold'])*10**6==int(z['sold_raw']))
    return dict(pool=TWO,poolUrl=z['pool_url'],pos=int(z['log']),input='VIRTUAL',output='OVER',paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==4663 and cp['start']==111631061 and cp['end']==143812788 and cp['rule']=='OC38-v1')
    for k,h in cp['sha'].items():check(hashlib.sha256((f/k).read_bytes()).hexdigest()==h)
    orders={i['tx']:i for i in records(f,'transactions')}
    bridge={i['tx']:i for i in records(f,'upstream')}
    payment={i['tx']:i for i in records(f,'payments')}
    receipt={i['tx']:i for i in records(f,'recipient')if i['kind']=='confirmed'}
    events=[]
    for z in records(f,'swaps'):
        h=z['tx'];o=orders.pop(h);u=bridge.pop(h);p=payment.pop(h);r=receipt.pop(h)
        check(all(z[k]==v==u[k] for k,v in o.items())and o['url']==tx(h))
        check(p['amount_raw']==z['sold_raw']and r['amount_raw']==z['received_raw']and r['to']==PAYEE and r['sender']==TWO and r['log']==z['receipt_log'])
        check(r['hash']==p['hash']==z['hash'] and p['log']==z['allocation_log'])
        n=f"{p['fee_count']} 次计提共 {z['sold']} USDG。日志 {u['log']} 换到 {z['paid']} VIRTUAL 并直接送入目标池。扣费后实收 {z['received']} OVER。"
        if int(p['delay']):n+=f"首次达到门槛后还等了 {p['delay']} 秒。"
        else:n+='本次结算达到门槛，同笔买入。'
        events.append(dict(id=h,block=int(o['block']),time=o['utc'],kind='direct',url=tx(h),label='直接买入 · 金库分成',note=n,legs=[leg(z,u)]))
    check(not orders and not payment and not receipt and not bridge and len(events)==cp['counts']['tx'])
    return events
def join(root,by):
    check(not by.get('OVER',{}).get('events'))
    f=root/RUN;base='../'+RUN
    by['OVER']=dict(symbol='OVER',name='Overcall',kind='direct',chain='Robinhood Chain',
        rule='获授权的运营方批量结算。USDG 金库按本次入账收入的 25% 计提，累计达到 1 USDG 后尝试换币。同一个合约所见的以太坊区块高度限一次通知。',
        path='USDG 先换 VIRTUAL，再换 OVER。只统计第二跳的池内金额和涨幅。首跳见明细和数据包，172 条直接分发 OVER 的记录单独排除。',
        destination='目标池转出约 78,711 OVER，代币合约收取 1%，指定地址净收约 77,924 OVER。该地址另有其他资金，未确认锁仓或销毁。',
        scope='金库从 2026-10-19 开始查。升级后 11-11 10:27 至 12-22 03:26 UTC 共 11 笔，末笔 12-14。11 月、12 月均为历史回放。未启用监控。',
        actors=[dict(label=k,address=a,url=E+'address/'+a)for k,a in [('交易入口',GAME),('USDG 金库',O),('付款合约',SINK),('第一跳池',ONE),('目标池',TWO),('收款地址',PAYEE)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=evidence(f))
