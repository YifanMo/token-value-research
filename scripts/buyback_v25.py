"""Ekubo L1. A Core log must belong only to the verified protocol order flow."""
from buyback_v031 import index,records
import hashlib,json
from collections import defaultdict
from decimal import Decimal as D,localcontext
RUN='research/buyback_paths/runs/20261221T213708Z-25/paths/ekubo/'
BUY='0x7ca5f67ee6025a4d433ca0595889c76cc960c48a'
DAO='0x1e0ef4162e42c9bf820c307218c4e41ccca6e9cc'
EK='0x04c46e830bb56ce22735d5d8fc9cb90309317d0f'
TW='0xd47f1b1edcfeabb08f6ebd8fc337c27e636c75ba'
CORE='0x00000000000014aa86c5d3c41765bb24e11bd701'
def check(x):
    if not x:raise ValueError('Ekubo order/price evidence mismatch')
def price(raw,p):
    ratio=int(raw,16)>>160
    sqrt=(ratio%2**94)<<(2+32*(ratio>>94))
    unit=D(sqrt)**2/2**256
    return (1/unit if p['token1']==EK else unit)*10**(18-int(p['decimals']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    test=json.loads((f/'checks.json').read_text())
    check(cp['full']==test['full']==test['incremental']==test['repeat'])
    for name,value in test['sha'].items():
        check(hashlib.sha256((f/(name+'.csv')).read_bytes()).hexdigest()==value)
    pools={p['pool_id']:p for p in records(f,'pool_keys')}
    acts={(i['order'],i['tx']):i for i in records(f,'actions')if i['event']=='update'}
    check(all(int(i['raw_paid'])>0 and i['transfer_log'] and i['buyer']==BUY and i['receiver']==CORE and i['buy']==EK and i['beneficiary']==DAO for i in acts.values()))
    claims=list(records(f,'claims'))
    check(len(claims)==120 and all(i['diff']=='0' and i['receiver']==DAO for i in claims))
    omit={(i['tx'],i['log']) for i in records(f,'excluded')}
    groups=defaultdict(list)
    total=0
    with localcontext() as ctx:
        ctx.prec=90
        for r,l in index(f):
            p=pools[l['poolId']]
            check(p['pool']==l['pool']==CORE and p['extension']==r['extension']==TW and r['beneficiary']==DAO and r['buyer']==BUY)
            check(r['kind']=='direct' and r['token_address']==EK and r['quote_address']==p['quote'] and p['symbol']==l['input'] and l['output']=='EKUBO')
            check(r['rule']==cp['version'] and int(r['block'])<=cp['end'] and int(r['event_log'])>l['pos'] and (r['tx'],r['log'])not in omit)
            a=[acts[(k,h)]for k,h in zip(r['orders'].split('|'),r['roll_hashes'].split('|'))]
            check(len(a)==len(r['orders'].split('|'))==len(r['rates'].split('|')) and all(i['pid']==l['poolId'] and int(i['unix'])<=int(r['left'])<int(r['right'])<=int(i['end'])for i in a))
            rate=sum(map(int,r['rates'].split('|')))
            check(rate==int(r['sale_rate']) and rate*(int(r['right'])-int(r['left']))>>32==int(r['paid_raw']))
            check(D(l['paid'])*10**int(p['decimals'])==int(r['paid_raw']) and D(l['amount'])*10**18==int(r['amount_raw'])>0)
            b,c=price(r['state0'],p),price(r['state1'],p)
            check(all(abs(v/D(l[k])-1)<D('1e-30') for v,k in [(b,'before'),(c,'after')]))
            check(abs((c/b-1)*100-D(r['move_pct']))<D('1e-29'))
            groups[r['tx']].append((r,l))
            total+=int(r['amount_raw'])
    check(len(groups)==cp['full']['tx'] and total==cp['full']['raw'] and sum(len(g)for g in groups.values())==cp['full']['legs'])
    events=[]
    for t in records(f,'transactions'):
        g=groups.pop(t['tx'])
        check(t['logs'].split('|')==[r['log']for r,l in g]and all(t['block_hash']==r['block_hash'] and t['block']==r['block'] and t['utc']==r['utc']for r,l in g))
        check(t['beneficiary']==DAO and t['buyer']==BUY and t['payer']==CORE)
        note='分时结算位于 '+ '、'.join('#'+r['event_log']+'（'+r['input']+' 累计 '+r['seconds']+' 秒）'for r,l in g)+'。只计该订单的池内产出，之后另行领取。'
        events.append(dict(id=t['tx'],time=t['utc'],block=int(t['block']),kind='direct',label='协议独占分时订单',url=t['url'],legs=[l for r,l in g],note=note))
    check(not groups)
    return events
def join(root,by):
    f=root/RUN
    events=evidence(f)
    check(not by.get('EKUBO',{}).get('events'))
    cfg=list(records(f,'configuration'))
    base='../'+RUN
    changes=[dict(time=r['utc'],url=r['url'],label=title)for r,title in [(cfg[0],'配置五个计价币，目标期 7 天'),(cfg[-1],'移交手续费提取权，新增 BOLD 配置')]]
    by['EKUBO']=dict(symbol='EKUBO',name='Ekubo',kind='direct',chain='Ethereum',
        rule='任何人可把已提取的费用加入分时订单。目标 7 天，剩余至少 3 天时可续单。有人操作池子才结算累计量，时间不固定。',
        path='手续费 → 回购合约 → Orders 预付 → Core 六个分时池。按订单有效流率核算，排除混合订单、零产出和其他人的同笔交易。',
        destination='治理代理 120 次实收 78,330.63 枚，含混合成交应得份额。图中只计独占订单产出 70,675.66 枚。另追到两次经中转地址存入跨链桥，未核对端。',
        scope='以太坊 2026-05-14 至 12-21 21:23 UTC。五池 12 月有直接成交，BOLD 仅见 5–6 月。排除 954 条混合成交和 7 条零产出。未启用监控。',
        actors=[dict(label=n,address=a,url='https://etherscan.io/address/'+a+'#code')for n,a in [('费用回购',BUY),('分时扩展',TW),('共享池',CORE),('治理代理',DAO)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=changes,events=events)
