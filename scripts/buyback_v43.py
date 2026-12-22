"""External launchpad payment for SHIB. Never classify as a SHIB treasury order."""
import hashlib,json
from pathlib import Path
from decimal import Decimal as D,localcontext
from functools import lru_cache
from collections import defaultdict
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T093004Z-43/paths/shib/'
B='0x72171144b37f22424803aa92a61ce0d827add3e9'
T='0x95ad61b0a150d79219dcf64e1e6cc01f0b64c4ce'
W='0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'
P='0x5764a6f2212d502bc5970f9f129ffcd61e5d7563'
R='0x2f62f2b4c5fcd7570a709dec05d68ea19c82a9ec'
DEAD='0xdead000000000000000042069420694206942069'
ROUTER='0x68b3465833fb72a70ecdf485e0e4c7bd8665fc45'
E='https://etherscan.io/'
def check(v):
    if not v:raise ValueError('SHIB external platform payment, split, ownership or reverse trade mismatch')
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def leg(r):
    check(r['v']=='ShibLaunchpad-43.1'and r['symbol']=='SHIB'and r['chain']=='1'and r['kind']=='linked'and not r['flag'])
    check(r['url']==E+'tx/'+r['tx']+'#eventlog'and r['pool']==P and not r['pool_id'] and r['pool_url']==E+'address/'+P)
    check(r['selector'] in ('0xfd424223','0xa73d9f42','0xd21f12e2') and r['entry']==r['payer']==r['recipient']==B)
    check(r['router']==ROUTER and r['input']=='WETH'and r['input_token']==W and r['output']=='SHIB'and r['output_token']==T)
    check(r['protocol']=='Uniswap V3'and r['fee_ppm']=='10000'and r['input_decimals']==r['output_decimals']=='18')
    check(r['router_call'].startswith(r['order_call']+'.')and r['pool_call'].startswith(r['router_call']+'.'))
    logs=[int(r[i]) for i in ['received_log','deposit_log','payment_log','log','burn_log','burn_event','distribution_log','event_log']]
    check(logs==sorted(set(logs)))
    qty,cost,dead,div=[int(r[i]) for i in 'amount_raw paid_raw dead_raw dividend_raw'.split()]
    check(qty==dead+div and dead==qty//7>0 and cost>0 and int(r['minimum'])<=qty)
    check(r['dead']==DEAD and len({r['project'],r['tracker'],B,P,DEAD,T})==6 and int(r['position'])>0)
    with localcontext() as c:
        c.prec=82
        check(D(r['paid'])*10**18==cost and D(r['amount'])*10**18==qty)
        a,b=D(r['sqrt0']),D(r['sqrt1'])
        check(b>a>0 and D(r['before'])==a*a/2**192 and D(r['after'])==b*b/2**192)
        check(D(r['move_pct'])==((b/a)**2-1)*100)
    return dict(pool=P,poolId='',poolUrl=r['pool_url'],pos=int(r['log']),input='WETH',output='SHIB',paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    r=verified().get((e.get('id'),str(l.get('pos'))))
    check(r and s=='SHIB'and e['kind']=='linked'and e['block']==int(r['block'])and e['time']==r['utc']and e['url']==r['url']and l==leg(r))
def join(root,by):
    check(not by.get('SHIB',{}).get('events'))
    f=root/RUN;cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['start']==25822101 and cp['pool']==P)
    for name,h in cp['sha'].items():check(hashlib.sha256((f/name).read_bytes()).hexdigest()==h)
    m={(i['tx'],i['log']):i for i in records(f,'market') if i['assigned']=='True'}
    flow={(i['tx'],i['log']):i for i in records(f,'flow')}
    trackers={(i['block'],i['tracker']):i for i in records(f,'trackers')}
    grouped=defaultdict(list);sells=defaultdict(list)
    for z in records(f,'swaps'):
        h=z['tx'];q=m.pop((h,z['log']));u=trackers[z['block'],z['tracker']]
        check(q['hash']==z['hash']and q['sender']==ROUTER and q['recipient']==B and u['project']==z['project'])
        check(q['sqrt0']==z['sqrt0']and q['sqrt1']==z['sqrt1']and q['pool']==P)
        check(z['paid_raw']==q['delta1']and int(z['amount_raw'])==-int(q['delta0']))
        for field,s,d,c in [('received_log',P,B,'amount_raw'),('burn_log',B,DEAD,'dead_raw'),('distribution_log',B,z['tracker'],'dividend_raw')]:
            v=flow.pop((h,z[field]))
            check(v['sender']==s and v['recipient']==d and v['value_raw']==z[c]and v['hash']==z['hash'])
        grouped[h].append(z)
    for s in records(f,'reverse'):
        check(s['pool'] in (P,R)and s['input']=='SHIB'and s['output']=='WETH'and int(s['sqrt0'])>int(s['sqrt1']))
        check(0<=int(s['low'])<=int(s['high'])<=int(s['sold_raw']))
        sells[s['tx']].append(s)
    out=[];paid=amount=0
    for t in records(f,'transactions'):
        h=t['tx'];v=grouped.pop(h);r=sells.pop(h,[])
        check(t['kind']=='linked'and int(t['legs'])==len(v) and int(t['reverse'])==len(r))
        check(all(all(z[k]==t[k]for k in ['block','hash','utc','tx','entry','payer','recipient','url'])for z in v))
        check('|'.join(z['log']for z in v)==t['logs'] and '|'.join(z['event_log']for z in v)==t['orders'])
        check(sum(int(z['amount_raw'])for z in v)==int(t['amount_raw']) and sum(int(z['paid_raw'])for z in v)==int(t['paid_raw']))
        check(sum(int(z['sold_raw'])for z in r)==int(t['sold_raw']))
        amount+=int(t['amount_raw']);paid+=int(t['paid_raw'])
        note='平台买入 '+str(len(v))+' 次。到账 #'+ '、'.join(z['received_log'] for z in v)+'，分红 #'+ '、'.join(z['distribution_log'] for z in v)+'，平台事件 #'+t['orders'].replace('|','、')+'。'
        if r:
            note+='同笔反向卖出 '+format(D(t['sold_raw'])/10**18,',.2f')+' SHIB，日志 #'+t['reverse_logs'].replace('|','、')+'。卖出另计，可能含原有库存。'
        out.append(dict(id=h,time=t['utc'],block=int(t['block']),url=t['url'],label='发币平台分账买入',kind='linked',legs=[leg(z)for z in v],note=note))
    edges=list(records(f,'edges'))
    check(not m and not grouped and not sells and len(out)==cp['count'] and sum(len(j['legs'])for j in out)==cp['legs'])
    check(sum(int(i['paid'])for i in edges)==paid and sum(int(i['amount'])for i in edges)==amount)
    check(edges[-1]['hash']==cp['hash']and int(edges[-1]['end'])==cp['end'])
    a='../'+RUN
    by['SHIB']=dict(symbol='SHIB',name='SHIB · 外部平台分账',chain='Ethereum',kind='linked',
        rule='ShibLaunchpad 将其他代币的流动性头寸所收 ETH 的 70% 记到各自账户。任何人可触发，允许分笔购买。没有 SHIB 项目方出资或授权的证据。',
        path='平台从固定的 Uniswap v3 WETH / SHIB 1% 池买入。图中只计买入。12 月 10 笔交易都出现同笔反向卖出，涉及原池与另一个 0.3% 池。',
        destination='约 1/7 转到指定销毁地址，总供应量未变。其余进各项目分红合约，领取后可能立即卖出。',
        scope='以太坊，2026-08-24 部署至 '+cp['through'].replace('T',' ')[:19]+' UTC。仅限平台分账，单列第三方。可手动更新，未启用监控。',
        actors=[dict(label=n,address=a0,url=E+'address/'+a0+'#code') for n,a0 in [('外部平台付款',B),('目标代币',T),('路由',ROUTER),('另一卖出池',R)]],
        source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=out)
