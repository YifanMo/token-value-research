"""Arbitrum MOR. Keep solver pool quantities apart from the Safe's debits and credits."""
import hashlib,json
from collections import defaultdict
from decimal import Decimal as D,localcontext
from buyback_v031 import records
RUN='research/buyback_paths/runs/20261221T221012Z-26/paths/mor/'
SAFE='0x151c2b49cdec10b150b2763df3d1c00d70c90956'
SETTLE='0x9008d19f58aabd9ed0d60971565aa8510560ab41'
MOR='0x092baadb7def4c3981454dd9c0a0d7ff07bcfc86'
WETH='0x82af49447d8a07e3bd95bd0d56f35241523fbab1'
POOL='0xe5cf22ee4988d54141b77050967e1052bd9c7f7a'
HANDLER='0x6cf1e9ca41f7611def408122793c358a3d11e5a5'
COMPOSABLE='0xfdafc9d1902f4e0b84f65f49f244b32b31013b74'
def check(ok):
    if not ok:raise ValueError('MOR Arbitrum order/settlement proof mismatch')
def leg(s,p):
    check(s['chain']=='42161' and s['kind']=='linked' and s['buyer']==s['beneficiary']==SAFE and s['settlement']==SETTLE)
    check(s['pool']==POOL and not s['pool_id'] and s['pool_url']=='https://arbiscan.io/address/'+POOL)
    check(s['url']=='https://arbiscan.io/tx/'+s['tx']+'#eventlog')
    check([s[k]for k in ('input','output','input_contract','output_contract','family','fee')]==['WETH','MOR',WETH,MOR,'Uniswap V3','3000'])
    check(p['handler']==HANDLER and p['sell']==WETH and p['buy']==MOR and p['to']==SAFE)
    check(p['amount']==s['debit_raw'] and int(s['credit_raw'])>=int(p['minimum']))
    check(p['step']==s['step'] and 0<=int(s['part_zero'])<int(p['n']))
    check(int(s['opens'])==int(p['t0'])+int(p['step'])*int(s['part_zero']))
    check(int(s['opens'])<=int(s['unix'])<=int(s['expires'])==int(s['opens'])+int(s['step'])-1)
    check(int(s['lag'])==int(s['unix'])-int(s['opens']) and s['batch_orders']=='1')
    check(len(s['order'])==114 and s['order'][66:106]==SAFE[2:] and int(s['order'][-8:],16)==int(s['expires']))
    order=[int(s[k])for k in ('order_log','pay_log','pool_credit','pool_debit','log','receive_log')]
    check(order==sorted(set(order)) and s['cow_sent_logs'] and s['cow_got_logs'] and s['prior_tx']!=s['tx'])
    check(int(s['paid_delta'])==int(s['debit_raw'])-int(s['paid_raw']) and int(s['output_delta'])==int(s['amount_raw'])-int(s['credit_raw']))
    with localcontext()as ctx:
        ctx.prec=90
        for field in ('amount','paid','debit','credit'):
            check(D(s[field])*10**18==int(s[field+'_raw'])>0)
        a,b=[D(s[k])**2/2**192 for k in ('sqrt0','sqrt1')]
        check(abs(a/D(s['before'])-1)<D('1e-33') and abs(b/D(s['after'])-1)<D('1e-33') and abs((b/a-1)*100-D(s['move_pct']))<D('1e-31'))
    return dict(pool=POOL,poolId='',poolUrl=s['pool_url'],pos=int(s['log']),input='WETH',output='MOR',paid=s['paid'],amount=s['amount'],before=s['before'],after=s['after'],move=float(s['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    test=json.loads((f/'checks.json').read_text())
    check(test['full']==test['incremental']==test['repeat']==cp['full'] and cp['chain']==42161)
    for k,v in test['sha'].items():check(hashlib.sha256((f/(k+'.csv')).read_bytes()).hexdigest()==v)
    plans={i['tx']:i for i in records(f,'plans')}
    ctx=[i for i in records(f,'contexts')if i['enabled']=='1']
    check(len(plans)==2 and all(x['start']==plans[x['tx']]['t0']for x in ctx)and {x['tx']for x in ctx}==set(plans))
    check(all(x['difference']=='0'for x in records(f,'balance')))
    ts={i['tx']:i for i in records(f,'transactions')}
    events=[];seen=set();totals=defaultdict(int)
    for s in records(f,'swaps'):
        t=ts.pop(s['tx'])
        check(all(s[k]==v for k,v in t.items())and s['order']not in seen)
        check(s['rule']==cp['version'] and cp['first']<=int(s['block'])<=cp['end'])
        seen.add(s['order'])
        for k,v in [('buyer_paid','debit_raw'),('buyer_received','credit_raw'),('pool_paid','paid_raw'),('pool_received','amount_raw')]:
            totals[k]+=int(s[v])
        note=f"第 {int(s['part_zero'])+1} 期，开放 {s['lag']} 秒后结算。多签在日志 {s['pay_log']} 付 {s['debit']} WETH，在 {s['receive_log']} 收到 {s['credit']} MOR。池端毛量另列。"
        events.append(dict(time=s['utc'],id=s['tx'],block=int(s['block']),url=s['url'],kind='linked',legs=[leg(s,plans[s['plan']])],label='第三方 · CoW 分时买入',note=note))
    check(not ts and len(events)==cp['full']['tx']==cp['full']['legs']==cp['full']['points'])
    check(all(cp['full'][k]==v for k,v in totals.items()))
    return events,plans
def join(root,by):
    check(not by.get('MOR',{}).get('events'))
    base='../'+RUN
    events,plans=evidence(root/RUN)
    changes=[dict(time=i['time'],url=i['url'],label=f"多签设置 {i['n']} 期，每期 {i['step']} 秒")for i in plans.values()]
    by['MOR']=dict(symbol='MOR',name='Morpheus',kind='linked',chain='Arbitrum',
        rule='社区多签把分时计划写入合约。11 月起每期 598 秒，12 月 7 日新计划改为 600 秒。可以提前算出允许成交的窗口和每期付款。',
        path='收款合约 → 多签 → wstETH 换 WETH → CoW 求解器买 MOR。窗口和限价受约束，合约未指定池。本段逐笔关联到同一座 Uniswap V3 池。',
        destination='多签实收与池子毛输出分开记。12 月 7 日把上一期余额约 40,182 枚分别转进销毁地址和锁仓地址。转出没有再次计入买入。',
        scope='Arbitrum One · 2026-11-06 至 12-21 21:53 UTC。两份计划的已执行部分共 6,520 笔。合约允许按期成交，无法保证下一期时刻或池。未启用监控。',
        actors=[dict(label=n,address=a,url='https://arbiscan.io/address/'+a+'#code')for n,a in [('社区多签',SAFE),('条件订单',COMPOSABLE),('分时规则',HANDLER),('CoW 结算',SETTLE)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=changes,events=events)
