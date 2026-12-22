"""AJNA reserve takers purchase on their own account. Never attribute bidder AMM spend to the protocol."""
import json
from decimal import Decimal
from collections import defaultdict
from buyback_v031 import index,records

RUN='research/buyback_paths/runs/20261221T151837Z-06/paths/'
def ajna(folder):
    read=lambda name:json.loads((folder/name).read_text())
    meta=read('summary.json')
    checks=read('checks.json')
    if checks['full']!=checks['replayed'] or checks['counter_tests']!=8:raise ValueError('AJNA checkpoints')
    excluded={r['tx'] for r in records(folder,'unmatched')}
    orders={r['tx']:r for r in records(folder,'orders') if r['status']=='linked'}
    accepted={r['pool']:r['symbol'] for r in records(folder,'pools')}
    paid={(r['tx'],r['log']):r for r in records(folder,'market')}
    grouped=defaultdict(list)
    for r,l in index(folder):
        h=r['tx'];z=orders[h]
        if h in excluded or r['kind']!='linked' or r['chain']!='1':raise ValueError('AJNA unjustified')
        if (l['output'],l['input'])!=('AJNA',accepted[r['pool']]):raise ValueError('AJNA bad direction')
        if r['receiver']!=z['bidder'] or r['auction_pool']!=z['loan'] or r['burn_log']!=z['burn'] or r['version']!=z['version']:raise ValueError('wrong order')
        if not int(r['receipt'])<int(z['delivery'])<int(z['burn'])<int(z['proceeds']) or int(r['sync'])+1!=int(r['log']):raise ValueError('bad auction flow')
        match=paid.pop((h,r['log']))
        if any(match[k]!=r[k] for k in ('pool','amount_raw','paid_raw','block')):raise ValueError('bad AJNA leg')
        if Decimal(l['amount'])*10**18!=int(r['amount_raw']) or Decimal(l['paid'])*10**18!=int(r['paid_raw']):raise ValueError('AJNA units')
        grouped[h].append((r,l))
    events=[]
    for h,z in orders.items():
        g=grouped.pop(h)
        if sum(int(r['amount_raw']) for r,l in g)!=int(z['gross_raw']) or int(z['gross_raw'])<int(z['burned_raw']) or len(g)!=int(z['legs']):raise ValueError('unmatched AJNA')
        burn=format(Decimal(z['burned_raw'])/10**18,'f')
        note=f"竞拍者 {z['bidder']} · 拍卖 #{z['auction']} · 交币 #{z['delivery']} · 销毁 #{z['burn']} 共 {burn} AJNA · 领取报价资产 #{z['proceeds']}。"
        if len(g)>1:note+='同一竞拍者走两个池。'
        events.append(dict(time=z['utc'],id=h,block=int(z['block']),url=z['url'],kind='linked',label='第三方竞拍 · '+z['version'],note=note,legs=[l for r,l in g]))
    if grouped or len(events)!=meta['tx'] or sum(len(e['legs']) for e in events)!=meta['legs']:raise ValueError('AJNA incomplete')
    base='../'+RUN+'ajna/'
    return dict(symbol='AJNA',chain='Ethereum',name='Ajna · 储备拍卖',kind='linked',
        rule='外部账户触发储备拍卖。竞拍者必须交 AJNA，借贷池销毁后付出报价资产。竞拍者可用库存，也可以临时买币。',
        path='竞拍者从 CANA 或 WETH 池拿到 AJNA → 支付给登记在册的借贷池 → 销毁。池子由竞拍者选。',
        destination='图表显示第三方在 AMM 买到的毛量。买入多出的部分未必交给协议，实际销毁量逐笔另列。',
        scope='2026-11-01 至 12-21 14:40 UTC。两版 ERC20 工厂共核 32 次竞拍成交，29 笔能关联两池，含 4 笔拆单。3 笔未归入。只覆盖两个已核 Uniswap V2 池。未计入协议直接买入。',
        actors=[dict(label='借贷工厂 '+v,address=a,url='https://etherscan.io/address/'+a+'#code') for v,a in [('V1','0xe6f4d9711121e5304b30ac2aae57e3b085ad3c4d'),('V2','0x6146dd43c5622bb6d12a5240ab9cf4de14edc625')]],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',
        channels=[dict(name='借贷 '+v,guide=base+v.lower()+'/图解.md',chart=base+v.lower()+'/scatter.html') for v in ('V1','V2')],
        changes=[],events=events)
def join(root,by):
    if 'AJNA' in by:raise ValueError('AJNA duplicate')
    by['AJNA']=ajna(root/RUN/'ajna')
