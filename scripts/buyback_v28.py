"""OHM YRF. Join auction settlement to fully reconciled seller-side pool flows."""
import hashlib,json
from functools import lru_cache
from collections import defaultdict
from pathlib import Path
from decimal import Decimal as D,localcontext
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261221T232029Z-28/paths/ohm/'
Y='0x271e35a8555a62f6ba76508e85dfd76d580b0692'
T='0x007f7735baf391e207e3aa380bb53c4bd9a5fed6'
A='0x007f7a1cb838a872515c8ebd16be4b14ef43a222'
OH='0x64aa3364f17a4d01c6f1751fd97c2bd3d7e7f1d5'
USDS='0xdc035d45d973e3ec169d2276ddab16f1e407384f'
def check(x):
    if not x:raise ValueError('OHM YRF pool / teller reconciliation failed')
def link(a):return 'https://etherscan.io/address/'+a[:42]
def tx(h):return 'https://etherscan.io/tx/'+h+'#eventlog'
@lru_cache(maxsize=1)
def proofs():
    return {(s['tx'],s['log']):s for s in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l):
    s=proofs().get((e['id'],str(l.get('pos'))))
    check(s and e['kind']==s['kind']=='linked' and e['url']==tx(e['id']) and e['block']==int(s['block']) and e['time']==s['utc'])
    check(l['pool']==s['pool'] and l.get('poolId','')==s['pool_id'] and l['poolUrl']==link(s['pool_id'] or s['pool']))
    check(l['input']==s['input'] and l['output']=='OHM' and D(l['paid'])==D(s['paid'])and D(l['amount'])==D(s['amount']))
    check(l.get('poolInputs')==(['DAI','WETH'] if s['pool_id'].startswith('0xc45d42f8')else None))
    check(l.get('move')==(float(s['move_pct'])if s['move_pct']else None))
    check((l.get('before')or '')==s['before'] and (l.get('after')or '')==s['after'])
def leg(s,p,call):
    check(s['chain']=='1' and s['seller']==s['receiver'] and int(s['output_log'])<int(s['offer']))
    check(s['pool']==p['pool']==call['pool'] and s['pool_id']==p['pool_id'] and s['pool_url']==link(p['id']))
    check(s['output_token']==OH and s['input']in p['inputs'].split('|') and call['output_first']=='True')
    check(s['tx']==call['tx'] and s['market']==call['market'] and s['seller']==call['seller'])
    with localcontext() as c:
        c.prec=90
        check(D(s['amount'])*10**9==int(s['amount_raw'])>0 and D(s['paid'])*10**int(s['input_decimals'])==int(s['paid_raw'])>0)
        if s['move_pct']:
            check(s['price_basis']in ('sqrtX96','reserves','weighted')and s['price0_raw']and s['price1_raw'])
            check(abs((D(s['after'])/D(s['before'])-1)*100-D(s['move_pct']))<D('1e-32'))
        else:check(s['family']=='Curve CryptoSwap'and s['anomaly']and not s['before']and not s['after'])
    obj=dict(pool=s['pool'],poolId=s['pool_id'],poolUrl=s['pool_url'],pos=int(s['log']),input=s['input'],output='OHM',paid=s['paid'],amount=s['amount'],before=s['before']or None,after=s['after']or None,move=float(s['move_pct'])if s['move_pct']else None)
    if '|'in p['inputs']:obj['poolInputs']=p['inputs'].split('|')
    return obj
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['rule']==hashlib.sha256((f/'rule.json').read_bytes()).hexdigest())
    for k,v in cp['sha'].items():check(hashlib.sha256((f/(k+'.csv')).read_bytes()).hexdigest()==v)
    check(all(int(i['differenceOH'])==int(i['differenceUSD'])==0 for i in records(f,'balance')))
    check(all(int(i['diff'])==0 for i in records(f,'rule_check')))
    pools={i['id']:i for i in records(f,'pools')}
    orders={i['tx']:i for i in records(f,'transactions')if i['kind']=='linked'}
    dates={i['market']:i for i in records(f,'markets')}
    calls={(i['tx'],i['log']):i for i in records(f,'pool_calls')}
    buys={i['tx']:i for i in records(f,'teller_calls')}
    grouped=defaultdict(list)
    for s in records(f,'swaps'):
        h=s['tx'];check(h in orders and all(s[k]==v for k,v in orders[h].items()))
        grouped[h].append(leg(s,pools[s['pool_id']or s['pool']],calls.pop((h,s['log']))))
    check(not calls and len(orders)==len(grouped)==cp['full']['tx'])
    events=[]
    for h,x in orders.items():
        m=x['market'];i=dates[m];legs=grouped[h]
        check(i['opened']<=x['utc']<i['closes']and x['quote']==USDS and x['token']==OH and x['buyer']==Y and x['teller']==T and x['auction']==A)
        check(buys[h]['verified']=='True' and buys[h]['market']==m and buys[h]['ohm']==x['got_raw'] and buys[h]['paid']==x['spent_raw'])
        check(D(x['got'])*10**9==int(x['got_raw']) and D(x['spent'])*10**18==int(x['spent_raw']))
        check(len(legs)==int(x['legs']) and sum(D(v['amount'])for v in legs)==D(x['got']))
        note=f"拍卖 #{m}。日志 {x['pay']} 支出 {x['spent']} USDS，日志 {x['credit']} 收到 {x['got']} OHM。竞拍者交币前从下列池子取得全部 OHM。"
        events.append(dict(id=h,block=int(x['block']),time=x['utc'],kind='linked',url=tx(h),label='第三方关联 · OHM 拍卖',note=note,legs=legs))
    return events
def join(root,by):
    check(not by.get('OHM',{}).get('events'))
    f=root/RUN;base='../'+RUN
    events=evidence(f)
    changes=[dict(time=z['time'],url=z['url'],label=z['label'])for z in records(f,'changes')if '创建'not in z['label']]
    by['OHM']=dict(symbol='OHM',name='Olympus',kind='linked',chain='Ethereum',
        rule='每三次心跳开一场 24 小时拍卖。协议拿 USDS 收购 OHM。83 场完整拍卖的首笔成交距开拍中位约 2 小时 16 分，池子由竞拍者选择。',
        path='竞拍者从一家或多家池子取得 OHM，经 Bond Teller 交给 Olympus。图表只列同笔交币量与池端净来源完全对齐的交易。池内付款币与协议支付的 USDS 分开记。',
        destination='回购合约在下次开拍前销毁持有的 OHM。期末尚余 11.952378262 OHM，销毁不重复计入成交。',
        scope='以太坊 · 2026-09-29 至 12-21 23:05:59 UTC。531 笔拍卖中 498 笔可关联到 14 池。赎回、混合来源等 33 笔未计入。25 腿缺价。未启用监控。',
        actors=[dict(label=k,address=a,url=link(a)+'#code')for k,a in [('协议收购',Y),('拍卖定价',A),('收付合约',T),('目标币',OH)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=changes,events=events)
