"""Bind the Base buyback tab to independently validated AVNT legs."""
import hashlib,json
from functools import lru_cache
from decimal import Decimal as D,localcontext
from pathlib import Path
from collections import defaultdict
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records

RUN='research/buyback_paths/runs/20261222T012109Z-33/paths/avnt/'
B='0xa75886ada4de4ba28f2385615216e48e7bea1410'
T='0x8a311d7048c35985aa31c131b9a13e03a5f7422d'
F='0x696f9436b67233384889472cd7cd58a6fb5df4f1'
AGG='0x0000000000001ff3684f28c67538d4d072c22734'
DEAD='0x000000000000000000000000000000000000dead'
TOKENS={'USDC':'0x833589fcd6edb6e08f4c7c32d4f71b54bda02913','WETH':'0x4200000000000000000000000000000000000006'}
def tx(h):return 'https://basescan.org/tx/'+h+'#eventlog'
def address(a):return 'https://basescan.org/address/'+a
def require(ok):
    if not ok:raise ValueError('AVNT buyback: wrong chain, order, evidence or pool amount')
@lru_cache(maxsize=1)
def proofs():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l):
    q=proofs().get((e.get('id'),str(l.get('pos'))))
    require(q and q['url']==e['url']==tx(e['id'])and e['kind']=='direct' and e['block']==int(q['block']) and e['time']==q['utc'])
    require(l==leg(q))
def leg(q):
    require(q['chain']=='8453' and q['kind']=='direct' and q['output_token']==F and q['output']=='AVNT')
    require(q['protocol']==B and q['final']==DEAD and not q['pool_id']and q['pool_url']==address(q['pool'])+'#code')
    require(TOKENS.get(q['input'])==q['input_token'] and {q['token0'],q['token1']}=={F,q['input_token']})
    require(q['token1'if int(q['side'])else'token0']==F)
    require(q['claim']and q['approval']and int(q['payment_log'])<int(q['credit_log'])<int(q['log'])<int(q['receipt_log']))
    with localcontext()as c:
        c.prec=90
        require(D(q['paid'])*10**int(q['input_decimals'])==int(q['paid_raw'])>0 and D(q['amount'])*10**18==int(q['amount_raw'])>0)
        def price(v):return D(v)**2*10**12/D(2**192)if q['input']=='USDC'else D(2**192)/D(v)**2
        p0,p1=[price(q[k])for k in ['sqrt0','sqrt1']]
        require(abs(p0-D(q['before']))<D('1e-42') and abs(p1-D(q['after']))<D('1e-42') and abs((p1/p0-1)*100-D(q['move_pct']))<D('1e-42'))
    return dict(pool=q['pool'],poolUrl=q['pool_url'],pos=int(q['log']),input=q['input'],output='AVNT',paid=q['paid'],amount=q['amount'],before=q['before'],after=q['after'],move=float(q['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    require(cp['chain']==8453 and cp['end']==73554432)
    for k,h in cp['sha'].items():require(hashlib.sha256((f/k).read_bytes()).hexdigest()==h)
    orders={x['tx']:x for x in records(f,'transactions')}
    events=[]
    states={(i['tx'],i['log']):i for i in records(f,'states')}
    balances={i['tx']:i for i in records(f,'balances')}
    approvals={i['tx']:i for i in records(f,'approvals')}
    claims={i['tx']:i for i in records(f,'claims')}
    groups=defaultdict(list)
    for q in records(f,'swaps'):
        row=orders[q['tx']];test=states.pop((q['tx'],q['log']))
        require(all(row[k]==q[k] for k in ('utc','url','hash','block','executor','version','claim','approval','receipt_log')))
        require(test['passed']=='1'and all(test[k]==q[k]for k in ('block','sqrt0','sqrt1','pool')))
        groups[q['tx']].append(leg(q))
    require(not states and len(orders)==len(groups)==cp['tx'])
    for h,x in orders.items():
        legs=groups[h];w=balances.pop(h);a=approvals.pop(h);c=claims.pop(x['claim'])
        require(x['recipient']==a['recipient']==DEAD and x['target']==a['asset']==F and x['payer']==x['initiator']==c['keeper']==B)
        require(c['sender']==T and x['entry']==a['spender']==AGG and a['target']==x['executor']and x['approval']==a['approval'])
        require(x['url']==tx(h) and int(x['claim_block'])<int(a['block'])<int(x['block'])and x['payment_raw']==c['claim_raw']==a['amount_raw'])
        require(int(w['usd0'])-int(w['usd1'])==int(x['payment_raw']) and int(w['dead1'])-int(w['dead0'])==int(x['received_raw']))
        require(int(w['exec_avnt1'])-int(w['exec_avnt0'])-int(w['other_avnt'])==int(x['exec_net_avnt']))
        require(len(legs)==int(x['legs'])and sum(int(D(i['amount'])*10**18)for i in legs)==int(x['gross_raw'])==int(x['received_raw'])+int(x['other_raw'])+int(x['exec_net_avnt']))
        note=f"指定钱包领取 {x['payment']} USDC，{x['wait']} 秒后经 0x 路由支付。{len(legs)} 次池内买入合计 {x['gross']} AVNT。日志 {x['receipt_log']} 向 dead 转入 {x['received']} AVNT。"
        if int(x['other_raw']):note+='另有 AVNT 分流。'
        if int(x['exec_net_avnt'])or int(x['exec_net_usdc']):note+='执行器库存有净变化。'
        if x['hook_raw']!='0':note+='V4 外层零额事件未重复计数。'
        events.append(dict(id=h,block=int(x['block']),time=x['utc'],kind='direct',url=tx(h),label='直接买入 · AVNT 费用回购',note=note,legs=legs))
    require(not balances and not approvals and not claims)
    return events
def join(root,by):
    require(not by.get('AVNT',{}).get('events'))
    f=root/RUN;base='../'+RUN
    by['AVNT']=dict(symbol='AVNT',name='Veranta · Avantis',kind='direct',chain='Base',
        rule='治理指定的钱包从合约领取费用，再逐次授权 USDC，调用 0x 路由买入。样本中每六小时一笔，合约没有规定时间、金额或交易池。',
        path='每笔可能拆到多个池。图上只画换回 AVNT 的终点成交。按链上日志计入实际池内输入，不重复计入 WETH 中转、零额 V4 事件或转账。',
        destination='路由直接把净额交给 dead 地址。另有少量分流与执行器库存变动，池子卖出的数量和 dead 收到的数量分开列示。',
        scope='Base · 2026-11-28 21:27:42 至 12-22 01:01:02 UTC。93 笔，7 池，186 条腿。主池参与 92 笔。缺少更早历史。未启用监控。',
        actors=[dict(label=k,address=a,url=address(a))for k,a in [('领取合约',T),('付款钱包',B),('授权入口',AGG),('AVNT',F),('销毁地址',DEAD)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=evidence(f))
