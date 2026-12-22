"""Swell Fee Flow. Only prior, reconciled, same-transaction auction bidder swaps."""
import hashlib,json
from collections import defaultdict
from decimal import Decimal as D,localcontext
from functools import lru_cache
from pathlib import Path
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261221T235510Z-29/paths/swell/'
C='0xf17b581496bc2669ce0931facaa1ade35029e85d'
S='0x0a6e7ba5042b38349e437ec6db6214aec7b35676'
B='0x000000000000000000000000000000000000dead'
V='0x000000000004444c5dc75cb358380d2e3de08a90'
IDS={'0xb1aabf4d36e1e062d7cd067b90c740d480934eb6933e47348f2f01f1eb71b1e8':'ETH','0x8592a6b99f79630f1df3781ee89149fbb12b01c7e1df0e82c4069981564cb409':'USDC'}
def check(ok):
    if not ok:raise ValueError('SWELL swap, auction, or token flow mismatch')
def tx(h):return 'https://etherscan.io/tx/'+h+'#eventlog'
@lru_cache(maxsize=1)
def proofs():
    return {(s['tx'],s['log']):s for s in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l):
    s=proofs().get((e['id'],str(l.get('pos'))))
    check(s and e['kind']==s['kind']=='linked' and e['url']==tx(e['id']) and e['block']==int(s['block']) and e['time']==s['utc'])
    check(l['pool']==s['pool']==V and l.get('poolId')==s['pool_id'] and l['poolUrl']==s['pool_url'])
    check(l['input']==s['input']==IDS.get(s['pool_id']) and l['output']=='SWELL' and l['paid']==s['paid'] and l['amount']==s['amount'])
    check(l.get('move')==float(s['move_pct']) and l.get('before')==s['before'] and l.get('after')==s['after'])
    check(not l.get('poolInputs'))
def leg(s,word):
    check(s['chain']=='1' and int(s['log'])<int(s['pool_output_log'])<int(s['position'])<int(s['auction_log']))
    check(s['received_by']==s['bidder'] or int(s['pool_output_log'])<int(s['route_log'])<int(s['position']))
    check(s['pool']==V and IDS.get(s['pool_id'])==s['input'] and s['pool_url']=='https://app.uniswap.org/explore/pools/ethereum/'+s['pool_id'])
    check(s['output_token']==S and s['output']=='SWELL' and s['swap_path'] and s['take_call'])
    check(word['result']=='PASS' and word['cohort']=='linked' and all(s[k]==word[k] for k in ('sqrt0','sqrt1','pool_id','block','tx','log')))
    with localcontext() as c:
        c.prec=90
        check(D(s['amount'])*10**18==int(s['amount_raw'])>0 and D(s['paid'])*10**int(s['input_decimals'])==int(s['paid_raw'])>0)
        check(abs((D(s['after'])/D(s['before'])-1)*100-D(s['move_pct']))<D('1e-32'))
    return dict(pool=V,poolId=s['pool_id'],poolUrl=s['pool_url'],pos=int(s['log']),input=s['input'],output='SWELL',paid=s['paid'],amount=s['amount'],before=s['before'],after=s['after'],move=float(s['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['rule']==hashlib.sha256((f/'rule.json').read_bytes()).hexdigest())
    for k,v in cp['sha'].items():check(hashlib.sha256((f/(k+'.csv')).read_bytes()).hexdigest()==v)
    orders={i['tx']:i for i in records(f,'transactions') if i['kind']=='linked'}
    words={(i['tx'],i['log']):i for i in records(f,'storage_check')if i['cohort']=='linked'}
    grouped=defaultdict(list)
    for s in records(f,'swaps'):
        h=s['tx'];check(h in orders and all(s[k]==v for k,v in orders[h].items()))
        grouped[h].append(leg(s,words.pop((h,s['log']))))
    check(not words and len(orders)==len(grouped)==cp['full']['tx'])
    events=[]
    for h,x in orders.items():
        legs=grouped[h];qty=int(x['paid_swell_raw']);gross=int(x['gross_raw'])
        check(x['controller']==C and x['dead']==B and x['token']==S and x['buy_call'] and x['supply_before']==x['supply_after'])
        check(int(x['dead1'])-int(x['dead0'])==qty>0 and gross>=qty and int(x['bidder0'])+gross-qty-int(x['returned_raw'])==int(x['bidder1']))
        check(len(legs)==int(x['legs']) and sum(int(D(v['amount'])*10**18)for v in legs)==gross)
        assets='、'.join(x[k]+' '+k for k in ('swETH','rswETH')if x[k])
        note=f"第 {x['period']} 期（从 0 编号）。竞拍者从下列池子取得 SWELL，日志 {x['position']} 支付 {x['paid_swell']} SWELL 至 dead。拍卖交付 {assets}，成交事件见日志 {x['auction_log']}。"
        events.append(dict(id=h,block=int(x['block']),time=x['utc'],kind='linked',url=tx(h),label='第三方关联 · Swell 费用拍卖',note=note,legs=legs))
    return events
def join(root,by):
    check(not by.get('SWELL',{}).get('events'))
    f=root/RUN;base='../'+RUN
    by['SWELL']=dict(symbol='SWELL',name='Swell',kind='linked',chain='Ethereum',
        rule='手续费以 swETH 和 rswETH 积累。竞拍者交 SWELL 换走选中的资产。报价在 14 天内线性降到零，每次成交立即重开，具体成交时刻由竞拍者决定。',
        path='竞拍者自行选择池子或使用库存。图中只计同一交易里先从池子买入、数量足够支付且资金流对齐的成交腿。池子毛输出和付款额分开计算。',
        destination='竞拍者直接把 SWELL 付到 dead 地址。已查 34 笔的合约总供应量都没有减少。',
        scope='以太坊 · 2026-02-26 至 12-21 23:31:35 UTC。34 笔拍卖有 13 笔关联两座 V4 池。库存、来源未证和先交后买的 21 笔未计入池指标。未启用监控。',
        actors=[dict(label=k,address=a,url='https://etherscan.io/address/'+a)for k,a in [('拍卖合约',C),('支付代币',S),('收款地址',B),('共享池管理器',V)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=evidence(f))
