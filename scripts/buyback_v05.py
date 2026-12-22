"""SmarDex public AutoSwapper. Preserve the two contracts under one token, keyed by (chain, tx, log)."""
import json
from collections import defaultdict
from decimal import Decimal,localcontext
from buyback_v031 import index,records

RUN='research/buyback_paths/runs/20261221T145423Z-05/paths/'
OLD='0x346c0ca93354383a31d78d4944290d51f3b3f920'
NEW='0xf25768968b0de2e9973ae47bb3d79ad5c8f6a9d4'
STAKE='0x80497049b005fd236591c3cd431dbd6e06eb1a31'
def sdex(path):
    read=lambda name:json.loads((path/name).read_text())
    scope=read('summary.json')['']
    check=read('test.json')
    if check['full']!=scope or check['replay']!='PASS':raise ValueError('SDEX audit')
    rows=defaultdict(list)
    credits={(r['tx'],r['credit']):r for r in records(path,'credits') if r['classification']=='by-executor'}
    works={(r['tx'],r['log']):r for r in records(path,'work')}
    accepted={r['pool']:r for r in records(path,'pools')}
    for r,l in index(path):
        # This schema stores the incoming contract address in token.
        l['output']=r['output']
        h=r['tx'];e=r['payer'];p=r['pool']
        c=credits.pop((h,r['credit']));w=works[h,r['work']]
        if e not in (OLD,NEW) or r['receiver']!=STAKE or r['chain']!='1' or r['kind']!='direct' or r['output']!='SDEX':raise ValueError('SDEX unauthorized')
        if (c['source'],c['amount_raw'],c['swap_sender'],w['executor'])!=(p,r['amount_raw'],e,e):raise ValueError('SDEX delivery')
        if (r['token'],r['paid_raw']) not in [(w['token0'],w['in0']),(w['token1'],w['in1'])]:raise ValueError('SDEX payment')
        if not (int(r['credit'])<int(r['pay'])<int(r['sync'])==int(r['log'])-1<int(r['work'])-1):raise ValueError('SDEX order')
        if accepted[p]['payer']!=e or accepted[p]['address']!=r['token']:raise ValueError('SDEX unknown pool')
        with localcontext() as ctx:
            ctx.prec=90
            if Decimal(r['paid'])*10**int(r['input_decimals'])!=int(r['paid_raw']) or Decimal(r['amount'])*10**18!=int(r['amount_raw']):raise ValueError('SDEX units')
            v=(Decimal(r['after'])/Decimal(r['before'])-1)*100
            if abs(v-Decimal(r['move_pct']))>Decimal('1e-18'):raise ValueError('SDEX price')
        rows[h].append((r,l))
    out=[]
    for t in records(path,'transactions'):
        h=t['tx'];g=rows.pop(h)
        if sum(int(r['amount_raw']) for r,_ in g)!=int(t['received_raw']) or int(t['legs'])!=len(g):raise ValueError('SDEX total')
        note='。'.join(('新' if r['payer']==NEW else '旧')+f"合约 · 支付 #{r['pay']} · 到账 #{r['credit']} · Work #{r['work']} · "+r['flags'] for r,l in g)
        out.append(dict(time=t['utc'],block=int(t['block']),id=h,kind='direct',label='公开触发 · 执行合约付款',note=note,url=t['url'],legs=[v for _,v in g]))
    if rows or credits or len(out)!=scope['tx']:raise ValueError('unreconciled')
    base='../'+RUN+'sdex/'
    return dict(symbol='SDEX',name='SmarDex · 手续费兑换',chain='Ethereum',kind='direct',
        rule='任何人可触发，输入币决定工厂直连池。按执行合约余额尝试兑换，报价保护可能使尝试落空。无固定周期。',
        path='两版 AutoSwapper → 对应工厂的直连池 → 质押合约。逐笔核对付款、换币和收币事件。',
        destination='SDEX 直接进入质押合约。排除已有库存划转、农场分发和其他付款人。部分输入来自历史余额，无法逐单位确认其收入来源。',
        scope='2023 年 9 月与 12 月局部、2026 年 11 月至 12 月 21 日 14:40 UTC。中间长段未查。近期 8 腿均在同笔加减仓，5 腿同笔建池。极薄的虚拟储备会产生极端涨幅，仅反映该池。两渠道按哈希合并。',
        actors=[dict(label=n,address=a,url='https://etherscan.io/address/'+a+'#code') for n,a in [('旧执行合约',OLD),('新执行合约',NEW),('质押收款',STAKE)]],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',
        channels=[dict(name=n,guide=base+k+'/图解.md',chart=base+k+'/scatter.html') for k,n in [('old','旧工厂'),('new','新工厂')]],
        changes=read('markers.json'),events=out)
def join(root,by):
    path=root/RUN
    if 'SDEX' in by:raise ValueError('SDEX duplicate')
    by['SDEX']=sdex(path/'sdex')
    sky=by['SKY']
    cp=json.loads((path/'sky/pending/26679448/checkpoint.json').read_text())
    if cp['rows']==len(sky['events']) and cp['added']==0:
        sky['scope']+=' 另核至 26,679,448（14:46:47 UTC），未增加成交。'
