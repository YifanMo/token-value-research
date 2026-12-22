"""TORUS protocol acquisition. Attribute the last pool leg, then classify its actual use."""
import hashlib,json
from pathlib import Path
from collections import defaultdict
from functools import lru_cache
from decimal import Decimal as D, localcontext
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T075206Z-40/paths/torus/'
E='https://etherscan.io/'
B='0xaa390a37006e22b5775a34f2147f81ebd6a63641'
P='0x7ff1f30f6e7eec2ff3f0d1b60739115bdf88190f'
TI='0xf19308f923582a6f7c465e5ce7a9dc1bec6665b1'
TT='0xb47f575807fc5466285e1277ef8acfbb5c6686e8'
W='0xc45a81bc23a64ea556ab4cdf08a86b61cdceea8b'
NFT='0xc36442b4a4522e871399cd717abdd847ab11fe88'
RT='0xe592427a0aece92de3edee1f18e0157c05861564'
ZERO='0x'+'0'*40
ROUTES={'TitanXBurn':('TITANX 买入销毁','0xd6d315a4'),'ETHBurn':('ETH 换汇后买入销毁','0x39b6ce64'),
        'TitanXBuild':('TITANX 买入补池','0xfc9b61ae'),'ETHBuild':('ETH 换汇后买入补池','0x53ad9b96')}
def check(ok):
    if not ok:raise ValueError('TORUS route, allocation, position, burn or pool mismatch')
def leg(z):
    check(z['v']=='torus-mainnet-40.1' and z['kind']=='direct' and z['symbol']=='TORUS' and z['chain']=='1' and not z['flag'])
    check(z['pool']==P and not z['pool_id'] and z['pool_url']==E+'address/'+P and z['url']==E+'tx/'+z['tx']+'#eventlog')
    check(z['route'] in ROUTES and z['method']==z['selector']==ROUTES[z['route']][1])
    check(z['frame'] and z['entry']==z['payer']==z['recipient']==B and z['router']==RT and int(z['deadline'])>=int(z['unix']))
    check(z['input_token']==TI and z['output_token']==TT and z['input']=='TITANX' and z['output']=='TORUS')
    check(z['input_decimals']==z['output_decimals']=='18' and z['fee_ppm']=='10000' and z['protocol']=='Uniswap V3')
    eth=z['route'].startswith('ETH')
    add=z['route'].endswith('Build')
    check(z['budget']==('ETH'if eth else'TITANX') and z['purpose']==('Build'if add else 'Burn'))
    paid,got=int(z['paid_raw']),int(z['amount_raw'])
    d=int(z['debit']);net=int(z['reported_raw'])
    check(int(z['tip'])==d*150//10000==d-net and net==int(z['spent'])>0)
    check(int(z['post_budget'])==int(z['post_spent'])==int(z['confirmed'])==d and int(z['prior_spent'])==0)
    check(int(z['balance'])-int(z['budget_after'])==d and z['event']==z['order_log'])
    if z['mode']=='already_allocated':
        check(int(z['periods'])==0 and int(z['prior_budget'])==d)
    else:
        check(z['mode']=='on_demand' and int(z['elapsed'])>600 and int(z['prior_budget'])==0)
        check(min(int(z['balance']),int(z['balance'])*int(z['rate'])//10000//144*int(z['periods']))==d)
    seq=['credit_log','paid_log','log']
    if eth:
        check(z['intermediate']==W and z['payment_wei']==z['reported_raw'] and int(z['titan_credit'])>=int(z['minimum_conversion'])>0)
        seq=['conversion_out','wrap','conversion_in','conversion_log']+seq
        size=int(z['titan_credit'])
    else:
        check(not z['conversion_log'] and not z['intermediate'] and z['fee_raw']==z['tip'])
        size=net
    check(size==int(z['source_allocated']) and paid==(size//2 if add else size)>0 and got>=int(z['minimum_target'])>0)
    if add:
        check(z['outcome']==NFT and int(z['actual_burn'])==0 and z['lp_ticket']=='1029195')
        check(int(z['lp_torus'])==got and int(z['lp_paid'])>0 and int(z['lp_paid'])+paid+int(z['remainder_ti'])==size)
        seq+=['lp_target_log','lp_titan_log','lp','lp_nft_log']
    else:
        check(z['outcome']==ZERO and not z['lp_ticket'] and not z['lp_torus'] and int(z['actual_burn'])==got)
    seq+=['burn_log','burn_event']+([]if eth else ['fee_log'])+['order_log']
    ns=[int(z[k])for k in seq];check(ns==sorted(set(ns)))
    with localcontext() as c:
        c.prec=90
        check(D(z['amount'])*10**18==got and D(z['paid'])*10**18==paid)
        a,b=map(D,(z['sqrt0'],z['sqrt1']))
        check(b>a>0 and D(z['before'])==a**2/(2**192) and D(z['after'])==b**2/(2**192))
        check(D(z['move_pct'])==((b/a)**2-1)*100)
    return dict(route=z['route'],pool=P,poolUrl=z['pool_url'],pos=int(z['log']),paid=z['paid'],amount=z['amount'],input='TITANX',output='TORUS',before=z['before'],after=z['after'],move=float(z['move_pct']))
@lru_cache(maxsize=1)
def verified():
    return {(r['tx'],r['log']):r for r in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l,s):
    check(s=='TORUS')
    z=verified().get((e['id'],str(l.get('pos'))))
    check(z and e['kind']=='direct' and e['block']==int(z['block']) and e['time']==z['utc'] and e['url']==z['url'] and l==leg(z))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['rule']=='torus-mainnet-40.1' and cp['monitoring'] is False)
    for file,digest in cp['sha'].items():check(hashlib.sha256((f/file).read_bytes()).hexdigest()==digest)
    edges=list(records(f,'edges'))
    check(cp['end']==int(edges[-1]['n']) and cp['hash']==edges[-1]['hash'] and cp['start']==int(edges[0]['n'])+1)
    market={(i['tx'],i['log']):i for i in records(f,'market') if i['assigned']=='True'}
    quotes={(i['tx'],i['log']):i for i in records(f,'quotes')}
    groups=defaultdict(list)
    for v in records(f,'swaps'):
        h=v['tx'];m=market.pop((h,v['log']))
        check(m['sender']==RT and m['recipient']==B and m['route']==v['route'] and m['blockhash']==v['blockhash'])
        check(m['quote_delta']==v['paid_raw'] and -int(m['target_delta'])==int(v['amount_raw']))
        check(m['pool']==v['pool'] and all(v[k]==m[k]for k in ['sqrt0','sqrt1','move_pct','tx_index']))
        q=quotes.pop((h,v['log']))
        check(q['pool']==P and q['minimum']==v['minimum_target'] and q['actual']==v['amount_raw'] and q['paid']==v['paid_raw'])
        if v['conversion_log']:
            q=quotes.pop((h,v['conversion_log']))
            check(q['pool']==W and q['minimum']==v['minimum_conversion'] and q['actual']==v['titan_credit'] and q['paid']==v['reported_raw'])
        groups[h].append(v)
    check(not market and not quotes)
    check(all(x['kind']=='collect_only'and x['tx'] not in groups for x in records(f,'excluded')))
    events=[]
    for r in records(f,'transactions'):
        h=r['tx'];g=groups.pop(h)
        check(int(r['legs'])==len(g) and r['logs']=='|'.join(x['log']for x in g))
        check(all(r[k]==v[k]for v in g for k in ('block','tx_index','origin','outer','blockhash','utc','kind','url')))
        check(int(r['payment_raw'])==sum(int(v['paid_raw'])for v in g) and int(r['amount_raw'])==sum(int(v['amount_raw'])for v in g))
        notes=[]
        for z in g:
            path=('换汇 #'+z['conversion_log']+'，')if z['conversion_log']else''
            end=('补池 #'+z['lp']+'，仓位 #'+z['lp_ticket'])if z['lp']else '销毁 #'+z['burn_log']
            notes.append(f"#{z['log']} {ROUTES[z['route']][0]}，{path}支付 #{z['paid_log']}，到账 #{z['credit_log']}，{end}，执行事件 #{z['order_log']}。")
        events.append(dict(id=h,time=r['utc'],block=int(r['block']),kind='direct',url=r['url'],label='协议出资买入',note='整笔交易中，'+''.join(notes),legs=[leg(v)for v in g]))
    check(not groups and len(events)==cp['counts']['tx'] and sum(len(e['legs'])for e in events)==cp['counts']['legs'])
    return cp,events
def join(root,by):
    check(not by.get('TORUS',{}).get('events'))
    f=root/RUN
    cp,events=evidence(f)
    check(cp['start']==26316189)
    a='../'+RUN
    actors=[dict(label=k,address=v,url=E+'address/'+v+'#code')for k,v in [('买入合约',B),('目标代币',TT),('支付代币',TI),('换汇池',W)]]
    routes={k:dict(name=v[0],purpose='Burn'if k.endswith('Burn')else'Build') for k,v in ROUTES.items()}
    channels=[dict(name=v[0],guide=a+k.lower()+'/图解.md',chart=a+k.lower()+'/scatter.html') for k,v in ROUTES.items()]
    by['TORUS']=dict(symbol='TORUS',name='Torus',chain='Ethereum',kind='direct',
        rule='每 10 分钟更新可用额度，等待外部调用。按四个账户分别结算，执行奖励占额度 1.5%。可以按来源和去向查看。',
        path='ETH 先换成 TITANX。四个入口均在同一个 Uniswap V3 池用 TITANX 买入 TORUS，费率 1%。下方只统计最后一跳。',
        destination='买入合约收到后同笔销毁或补入自己的流动性仓位。仅领取手续费后销毁的交易单列，未计入买入。',
        scope='2026-11-01 至 '+cp['through'][:19].replace('T',' ')+' UTC。仅覆盖指定合约和池，早期交易未计入。可手动更新，未启用自动监控。',
        source=a+'核验.md',guide=a+'图解.md',pack=a+'README.md',chart=a+'scatter.html',
        actors=actors,routes=routes,channels=channels,events=events,changes=list(records(f,'changes')))
