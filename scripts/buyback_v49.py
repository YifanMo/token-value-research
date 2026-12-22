"""Ethereum TITANX. Verify the origin pivot, gross pool legs, inventory burns and amounts independently."""
import hashlib,json
from decimal import Decimal as D, localcontext
from functools import lru_cache
from pathlib import Path
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T114836Z-49/'
T='0xf19308f923582a6f7c465e5ce7a9dc1bec6665b1'
W='0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'
V2='0x410e10c33a49279f78cb99c8d816f18d5e7d5404'
V1='0x1393ad734ea3c52865b4b541cf049dafd25c23a5'
P='0xc45a81bc23a64ea556ab4cdf08a86b61cdceea8b'
R='0xe592427a0aece92de3edee1f18e0157c05861564'
TOR='0xc7cc775b21f9df85e043c7fdd9dac60af0b69507'
E='https://etherscan.io/'
KINDS=('direct','linked')
def check(b):
    if not b:raise ValueError('TITANX payment, attribution, pool, inventory or price mismatch')
@lru_cache(maxsize=1)
def verified():
    return {(r['tx'],r['log']):r for k in KINDS for r in records(Path(__file__).resolve().parents[1]/RUN/'paths/titanx'/k,'swaps')}
def leg(z):
    check(z['rule']=='titan49.1'and z['chain']=='1'and not z['flag']and z['kind']in KINDS)
    check(z['pool']==P and z['pool_url']==E+'address/'+P and not z['pool_id']and z['url']==E+'tx/'+z['tx']+'#eventlog')
    check(z['input']=='WETH'and z['output']=='TITANX'and z['token0']==W and z['token1']==T and z['receiver']==V2)
    check(z['protocol']=='Uniswap V3'and z['fee_ppm']=='10000'and z['decimals_in']==z['decimals_out']=='18')
    cost,qty,gross,tip=(int(z[k])for k in ['paid_raw','amount_raw','gross_raw','incentive_raw'])
    check(qty>=int(z['minimum'])and min(qty,cost)>0 and qty==int(z['received_raw'])and int(z['liquidity'])>0)
    check(z['pool_call'].startswith(z['action_call']+'.'))
    check(int(z['pool_credit_log'])<int(z['pool_debit_log'])<int(z['log'])<int(z['event_log']))
    if z['kind']=='direct':
        check(z['method']=='buynBurn'and z['channel']=='V2'and z['wallet']==z['payer']==z['entry']==z['recipient']==V2)
        check(z['origin']==z['initiator']and z['receipt_log']==z['pool_credit_log']and z['sqrt_call']==z['sqrt0'])
        check(int(z['log'])<int(z['burn_log'])<int(z['event_log'])and int(z['burn_raw'])==qty+int(z['extra_burn_raw'])>=qty)
        check(cost+tip==gross==min(int(z['available']),int(z['cap']))and gross*3300//1000000==tip)
    else:
        check(z['channel']=='TORUS'and z['wallet']==z['entry']==z['recipient']==TOR and z['payer']==R)
        check(z['method']in ('stakeTorus','createTorus')and not z['burn_log']and not z['burn_raw']and tip==0)
        check(gross*int(z['rate'])//10000==cost and 0<int(z['rate'])<=431 and int(z['log'])<int(z['receipt_log'])<int(z['event_log']))
    with localcontext()as ctx:
        ctx.prec=85
        check(D(z['paid'])*10**18==cost and D(z['amount'])*10**18==qty)
        a,b=int(z['sqrt0']),int(z['sqrt1'])
        check(a>b>0 and D(z['before'])==D(2**192)/(a*a)and D(z['after'])==D(2**192)/(b*b))
        check(D(z['move_pct'])==D(a*a-b*b)*100/(b*b))
    return dict(pool=P,poolId='',poolUrl=z['pool_url'],pos=int(z['log']),input='WETH',output='TITANX',paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
def check_leg(e,l,s):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(z and s=='TITANX'and z['kind']==e['kind']and e['block']==int(z['block'])and e['time']==z['utc']and e['url']==z['url']and l==leg(z))
def join(root,by):
    check(not by.get('TITANX',{}).get('events'))
    root0=root/RUN;folder=root0/'paths/titanx'
    check(hashlib.sha256((folder/'verified-flows.json').read_bytes()).hexdigest()=='be63700e6f9882e8f7fafcbf2e090f4b09034b86478db60ffdfbdeb7438954b2')
    details=json.loads((folder/'verified-flows.json').read_text())
    events=[];markers=[];seen=set()
    sources={i['tx']:i for i in records(folder/'direct','budgets')}
    fees={(i['tx'],i['swap_log']):i for i in records(root0/'raw/audit/all','torus')if i['case']=='torus_eth'}
    for kind in KINDS:
        f=folder/kind;cp=json.loads((f/'checkpoint.json').read_text())
        check(cp['chain']==1 and cp['pool']==P and cp['kind']==kind and cp['end']==26685672)
        for name,sha in cp['sha'].items():check(hashlib.sha256((f/name).read_bytes()).hexdigest()==sha)
        txs={i['tx']:i for i in records(f,'transactions')}
        check(len(txs)==cp['trades']==cp['legs']==cp['points'])
        for z in records(f,'swaps'):
            h=z['tx'];t=txs.pop(h)
            check(h not in seen and t['logs']==z['log']and t['orders']==z['event_log']and t['legs']=='1')
            seen.add(h)
            check(z['kind']==kind and all(z[k]==t[k]for k in ['kind','hash','block','url','utc','payer','entry','receiver','receipt_log','paid_raw','amount_raw']))
            if kind=='direct':
                budget=sources.pop(h)
                check(budget['paid']==z['paid']and budget['utc']==z['utc'])
                origin='TITANX 分账'if D(budget['from_token'])else'Titan Legends NFT 订单分账'
                label='V2 直接买入'
                note=origin+'。回购事件 #'+z['event_log']+'，到账 #'+z['receipt_log']+'，销毁 #'+z['burn_log']+'。另含库存 '+format(D(z['extra_burn_raw'])/10**18,',.3f')+' TITANX，已剔除库存。'
            else:
                flow=fees.pop((h,z['log']))
                check(flow['buyer']==TOR and flow['receiver']==V2 and flow['credit_raw']==z['amount_raw']and flow['allocated_raw']==z['paid_raw']and flow['log']==z['receipt_log'])
                label='TORUS 分账换汇'
                note='外部费用事件 #'+z['event_log']+'，池交币 #'+z['pool_credit_log']+'，V2 到账 #'+z['receipt_log']+'。按 '+str(int(z['rate'])/100)+'% 兑换，后续库存销毁另计。'
            ev=details.pop(h)
            check(ev['sender']==z['origin']and ev['buyer']==z['entry']and ev['payer']==z['payer']and ev['receiver']==V2)
            check([int(z['pool_credit_log']),P,z['recipient'],z['amount'],'TITANX']in ev['transfers'])
            check([int(z['pool_debit_log']),z['payer'],P,z['paid'],'WETH']in ev['transfers'])
            events.append(dict(id=h,verifiedFlow=ev,time=z['utc'],block=int(z['block']),url=z['url'],label=label,kind=kind,note=note,legs=[leg(z)]))
        check(not txs)
        markers.extend(dict(**x,kind=kind)for x in records(f,'changes'))
    check(not fees and not sources and not details)
    a='../'+RUN;path=a+'paths/titanx/'
    by['TITANX']=dict(symbol='TITANX',name='TITANX · 两类付款人',chain='Ethereum',kind='direct',
        rule='V2 需要有 WETH，且距上次超过 16,800 秒。调用者获预算的 0.33%。第三方 TORUS 收 ETH 时另取 4.31% 换币，两类独立统计。',
        path='两条路径都买入 Uniswap v3 的 WETH / TITANX 1% 池。V2 直接付款。TORUS 经路由付款，用户直接交币时跳过兑换。',
        destination='V2 买后清空账户内的 TITANX，包含旧库存。TORUS 只转入 V2，到账时不保证销毁。旧版领取 LP 费用另列。',
        scope='直接从 2025-03-08 起，最近一笔 2026-08-29。关联从 2026-08-01 起。两者核至 2026-12-22 11:34:47 UTC。两笔直接买入来自协议分账，另四笔来自 NFT 结算。手动更新，未启用监控。',
        actors=[dict(label=n,address=v,url=E+'address/'+v+'#code')for n,v in [('直接付款 V2',V2),('TORUS 分账',TOR),('旧版 V1',V1),('代币',T),('路由',R),('接收库存 V2',V2)]],
        receiptFiles=True,researchPaths={'direct':['直接付款 V2',None,'接收库存 V2','清空库存'],'linked':['TORUS 分账','路由',None,'TORUS 分账','接收库存 V2']},
        guide=path+'direct/图解.md',chart=path+'direct/scatter.html',pack=a+'复算.md',source=a+'证据.md',
        channels=[dict(name='TORUS 关联',guide=path+'linked/图解.md',chart=path+'linked/scatter.html')],changes=markers,events=events)
