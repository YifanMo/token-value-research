"""GONE's protocol-funded final leg. The first pool and reward transfers are checks, not further purchases."""
import hashlib,json
from pathlib import Path
from functools import lru_cache
from decimal import Decimal as D,localcontext
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T034145Z-38/paths/gone/'
G='0x0e2980fecae65b07ecc5b59e6e6a1c727147fe94'
F='0x0b7aa5d0a306bc65855419e798e6811fab9c7777'
PAIR='0x2cd15f5f2e9634f1a8a92f4a5e5a1313ae114d69'
INTER='0x1d5f026cc3ba68da7251976d65c61a7351667a3a'
MID='0x094adb9ab02ed230697297c219073dc8c69df0df'
WM='0x3bd359c1119da7da1d913d1c4d2b7c461115433a'
RX='0x73ca9094d791546704f460cefd5fbfb0140c1130'
ST='0x2e67b195e5148825487b310ffab94868b9f0587a'
ROUTER='0x8986c8fd44eb85294a725a7e61af35e76ba26f91'
EX='https://monadscan.com/'
def check(ok):
    if not ok:raise ValueError('GONE vault, route, target pool, funds or distribution mismatch')
@lru_cache(maxsize=1)
def verified():
    return {(s['tx'],s['log']):s for s in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def leg(r):
    check(r['chain']=='143' and r['kind']=='direct' and r['version']=='GONE38-v1' and r['url']==EX+'tx/'+r['tx'])
    check(r['entry']==r['recipient']==r['payer']==G and r['router']==ROUTER and r['selector']=='0xa73b00b7')
    check(r['pool']==PAIR and not r['pool_id'] and r['pool_url']==EX+'address/'+PAIR)
    check(r['input']=='BNCB' and r['output']=='GONE' and r['input_token']==MID and r['output_token']==F and r['input_decimals']==r['output_decimals']=='18')
    check(r['stake']==ST and r['mining']==RX and not r['burned'])
    idx=[int(r[k])for k in ('deposit_log','fee_log','sync','log','miner_log','stake_log','staking_event','position')]
    check(idx==sorted(set(idx)))
    x,y,v,w,fee,paid,got,m,s=[int(r[k])for k in ('quote_before','token_before','quote_after','token_after','fee_raw','paid_raw','amount_raw','miner_raw','stake_raw')]
    check(0<paid and 0<got==int(r['purchased_raw']) and fee==paid*135//10000 and r['fee_bps']=='135')
    check(v-x==int(r['net_quote_raw'])==paid-fee and y-w==got and m+s==got and m==9*got//10)
    check(int(r['mon_raw'])>0 and 0<int(r['amount_min_raw'])<=got)
    with localcontext() as ctx:
        ctx.prec=84
        for k in ('mon','paid','amount','purchased','fee'):
            check(D(r[k])*10**18==int(r[k+'_raw']))
        p=D(x)/y;q=D(v)/w
        check(0<p<q and abs(p-D(r['before']))<D('1e-60')and abs(q-D(r['after']))<D('1e-60')and abs((q/p-1)*100-D(r['move_pct']))<D('1e-60'))
    return dict(pool=PAIR,poolUrl=r['pool_url'],pos=int(r['log']),input='BNCB',output='GONE',paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    r=verified().get((e.get('id'),str(l.get('pos'))))
    check(s=='GONE' and r and e['kind']=='direct' and e['time']==r['utc'] and e['url']==r['url'] and int(r['block'])==e['block'] and l==leg(r))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==143 and cp['start']==104750589 and cp['end']==132933419 and cp['rule']=='GONE38-v1')
    for key,val in cp['sha'].items():check(hashlib.sha256((f/key).read_bytes()).hexdigest()==val)
    txs,first,acct,terms=({u['tx']:u for u in records(f,q)}for q in ('transactions','intermediate','balances','terms'))
    out=[]
    for z in records(f,'swaps'):
        h=z['tx'];t=txs.pop(h);a=first.pop(h);c=acct.pop(h);d=terms.pop(h)
        check(all(z[k]==v==a[k] for k,v in t.items()))
        check(a['pool']==INTER and a['output_token']==MID and a['input_token']==WM and a['classified']=='intermediate')
        check(a['paid_raw']==z['mon_raw']==d['threshold'] and a['amount_raw']==z['paid_raw'] and int(a['log'])<int(z['deposit_log']))
        check(d['called_by']==z['caller'] and (d['operator']=='1' or d['owner']==d['called_by']) and d['pause']=='0' and d['seq']==z['nonce'] and d['router']==z['router'])
        def change(k):return int(c['after_'+k])-int(c['before_'+k])
        check(change('spent')==int(c['other_mon'])-change('balance')==int(t['mon_raw']) and change('bought')==int(z['amount_raw']))
        for k in ('miner','stake'):check(change(k)-int(c['other_'+k])==int(t[k+'_raw']))
        check(change('vault')==int(c['other_vault']) and change('asset')==-int(z['amount_raw']) and change('quote')==int(z['net_quote_raw']))
        for k in ('quote','token'):
            for side in ('before','after'):check(z[k+'_'+side]==c[side+'_'+('asset'if k=='token'else k)])
        note=f"金库付出 {z['mon']} MON。首跳 #{a['log']} 换 BNCB，末池另收 {D(z['fee']):.6f} BNCB。GONE 到账 #{z['deposit_log']}，挖矿 #{z['miner_log']}、质押 #{z['stake_log']}。"
        if z['anomaly']:note+='同块另有资金变动，已分开核对。'
        out.append(dict(id=h,block=int(z['block']),time=z['utc'],kind='direct',url=z['url'],label='游戏金库回购 · 补充奖励',note=note,legs=[leg(z)]))
    check(not txs and not first and not acct and not terms and len(out)==cp['counts']['tx'])
    return out
def join(root,by):
    f=root/RUN;a='../'+RUN
    check(not by.get('GONE',{}).get('events'))
    events=evidence(f)
    by['GONE']=dict(symbol='GONE',name='Guess One',chain='Monad',kind='direct',
        rule='授权操作员或所有人提交购买。付款必须等于当时的门槛，另有暂停、单笔、小时和每日限制。已核购买均为 1,000 MON，资金充足仍可能长期没有成交。',
        path='金库用 MON 经 WMON 换取 BNCB，再在一个目标池买入 GONE。只统计第二跳。池子从输入额另划出 1.35%，图中价格按实际储备变化计算。',
        destination='GONE 先回到金库，同笔按约 90% 和 10% 分给挖矿与质押合约。没有计作销毁，后续领取与卖出未知。',
        scope=f"2026-09-14 至 12-22 05:42 UTC，共 {len(events)} 笔。末笔 {events[-1]['time'][:10]}，此后未见累计支出增加。仅核实这座金库，历史观察，未启用监控。",
        actors=[dict(label=n,address=u,url=EX+'address/'+u)for n,u in [('金库',G),('路由',ROUTER),('中转池',INTER),('目标代币',F),('挖矿接收',RX),('质押接收',ST)]],
        source=a+'code/执行规则.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=events)
