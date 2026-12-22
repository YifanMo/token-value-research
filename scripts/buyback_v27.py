"""Gnosis Chain DAO-Ops, linked CoW fills only. Keep wallet and per-pool money separate."""
import hashlib,json
from collections import defaultdict
from decimal import Decimal as D,localcontext
from functools import lru_cache
from pathlib import Path
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261221T224226Z-27/paths/gno/'
OPS='0x5c95d67fed6d3183b6ffaef4edb8a86ee0bc11d5'
GNO='0x9c58bacc331c9aa871afd802db6379a98e80cedb'
CC='0xfdafc9d1902f4e0b84f65f49f244b32b31013b74'
COW='0x9008d19f58aabd9ed0d60971565aa8510560ab41'
TWAP='0x6cf1e9ca41f7611def408122793c358a3d11e5a5'
VAULTS={'0xba12222222228d8ba445958a75a0704d566bf2c8','0xba1333333333a1ba1108e8412f11850a5c319ba9'}
def txlink(h):return 'https://gnosisscan.io/tx/'+h+'#eventlog'
def address(a):return 'https://gnosisscan.io/address/'+a[:42]
def check(cond):
    if not cond:raise ValueError('invalid GNO linked order or pool evidence')
@lru_cache(None)
def permitted():
    path=Path(__file__).resolve().parents[1]/RUN
    check(hashlib.sha256((path/'pools.csv').read_bytes()).hexdigest()=='5121ba48163b88c39068ba63f03be182392f35d03390d2ca0c939d2aa578b17c')
    return {r['id']:r for r in records(path,'pools')}
def check_leg(e,l):
    k=l.get('poolId')or l['pool']
    p=permitted().get(k)
    check(p and p['pool']==l['pool'] and p['pool_id']==(l.get('poolId')or''))
    check((p['pool']in VAULTS)==bool(p['pool_id']))
    check(e['kind']=='linked'and e['url']==txlink(e['id'])and l['poolUrl']==address(k))
    inputs=p['inputs'].split('|')
    check(l['input']in inputs and l['output']=='GNO')
    check((l.get('poolInputs')or [l['input']])==inputs)
    check((l.get('move') is not None)==(int(p['points'])>0))
def convert(v,p):
    check(v['kind']=='linked' and not v['reason'] and not v['other_gno'] and v['output_contract']==GNO)
    check(v['input_contract']!=GNO and v['path'].split('|')[0]==v['pool_credit'])
    check(int(v['pool_debit'])!=int(v['pool_credit']) and int(v['log'])not in (int(v['pool_credit']),int(v['pool_debit'])))
    with localcontext()as ctx:
        ctx.prec=85
        for name,d in [('paid','input_decimals'),('amount','output_decimals')]:
            check(D(v[name])*(10**int(v[d]))==int(v[name+'_raw'])>0)
        move=None
        if v['family']in ('v2','v3'):
            check(v['pre0']and v['post0']and v['prev_block'] and int(v['prev_block'])<=int(v['block']))
            before,after=D(v['before']),D(v['after'])
            check(after>before>0 and abs((after/before-1)*100/D(v['move_pct'])-1)<D('1e-48'))
            move=float(v['move_pct'])
        else:check(not any(v[k]for k in ['before','after','move_pct']))
    leg=dict(pool=v['pool'],poolId=v['pool_id'],poolUrl=v['pool_url'],pos=int(v['log']),input=v['input'],output='GNO',paid=v['paid'],amount=v['amount'],before=v['before']or None,after=v['after']or None,move=move)
    if '|'in p['inputs']:leg['poolInputs']=p['inputs'].split('|')
    return leg
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    tests=json.loads((f/'checks.json').read_text())
    check(cp['chain']==100 and cp['full']==tests['incremental']==tests['repeat']==tests['full'] and tests['overlap']>0)
    check(cp['sha']['swaps']=='86f7724e355c010171d033a0b6799ed301bead0092bd715a305e2636b66b49cf')
    for name,digest in cp['sha'].items():check(hashlib.sha256((f/(name+'.csv')).read_bytes()).hexdigest()==digest)
    check(all(int(i['difference'])==0 for i in records(f,'balance')))
    plans={v['tx']:v for v in records(f,'plans')}
    src={i['tx']:i for i in records(f,'transactions')if i['kind']=='linked'}
    check(len(src)==cp['full']['tx']==len(set(i['order']for i in src.values())))
    legs=defaultdict(list);pools=permitted()
    for v in records(f,'swaps'):
        t=src[v['tx']]
        check(all(v[k]==x for k,x in t.items()))
        legs[t['tx']].append(convert(v,pools[v['pool_id']or v['pool']]))
    events=[]
    for h,t in src.items():
        check(t['chain']=='100' and t['url']==txlink(h)and t['rule']==cp['version'] and t['buyer']==t['beneficiary']==OPS and t['settlement']==COW)
        check(int(t['order_log'])<int(t['pay_log'])<int(t['receive_log']))
        p=plans[t['plan']]
        check(t['debit_raw']==p['amount'] and t['sold_token']==p['sell']and p['buy']==GNO and p['to']==OPS and p['handler']==TWAP)
        ls=legs.pop(h);check(len(ls)==int(t['legs'])>0 and sum(int(D(v['amount'])*10**18)for v in ls)==int(t['gross_raw']))
        note=f"第 {int(t['part_zero'])+1} 期，开放 {t['lag']} 秒后结算。多签在日志 {t['pay_log']} 付 {t['debit']} {t['paid_currency']}，在 {t['receive_log']} 收 {t['credit']} GNO。下列为池端毛量。"
        if any(l['move']and l['move']>1e6 for l in ls):note+=' 含极端池价，详见图解。'
        events.append(dict(time=t['utc'],id=h,block=int(t['block']),kind='linked',label='CoW 分时买入 · 第三方关联',url=t['url'],note=note,legs=ls))
    check(not legs)
    return events,plans
def join(root,by):
    check(not by.get('GNO',{}).get('events'))
    f=root/RUN;base='../'+RUN
    events,plans=evidence(f)
    markers=[dict(time=p['utc'],url=p['url'],label=f"多签设定 {p['n']} 期，每期 {p['step']} 秒")for p in plans.values()]
    for v in records(f,'all_instructions'):
        desc={'remove':'旧分时计划撤销','ChangedMasterCopy':'多签升级至 1.5.0','swapOwner':'多签更换签署地址'}.get(v['action'])
        if desc:markers.append(dict(time=v['utc'],url=v['url'],label=desc))
    by['GNO']=dict(symbol='GNO',name='GnosisDAO',kind='linked',chain='Gnosis Chain',
        rule='DAO-Ops 多签分 14 份计划委托 CoW 购买 GNO。每期开放时间和付款可计算。限价、撤销和求解器选池都会影响实际成交。',
        path='流动性钱包拨款 → 运营多签支付 USDC.e、wstETH、sDAI 或 EURe → 求解器选池或拆单 → GNO 回到运营多签。',
        destination='部分 GNO 已转入主金库。金库调拨不重复计数。逐池只列最后换出 GNO 的腿，池输出与多签到账分开。',
        scope='2026-09-22 至 12-21 22:43 UTC。6,643 笔订单中，52 笔还含其他 GNO 买卖，未计入。95 池中 57 池有前后价，24 个极端涨幅已复核。未启用监控。',
        actors=[dict(label=label,address=a,url=address(a)+'#code')for label,a in [('运营多签',OPS),('条件订单',CC),('分时合约',TWAP),('结算',COW)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=markers,events=events)
