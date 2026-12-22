"""CC. The swap excludes the hook's skim, a separate payment goes to the caller."""
import hashlib,json
from pathlib import Path
from decimal import Decimal as D,localcontext
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T090934Z-42/paths/cc/'
B='0xcdb1889ae12074d750cd9b8531b692015465e0dd'
T='0x28ef14a55dc93cdcb9001fa038a184967146c789'
H='0x866f31562dde70d7b989c2529a9deffffd3be8cc'
P='0x000000000004444c5dc75cb358380d2e3de08a90'
ID='0xefc18ac111d3cc075f7518574971951fc5907ab2e802cc2617f267a32240aa3e'
E='https://etherscan.io/'
def check(v):
    if not v:raise ValueError('CC pool, net settlement, caller reward or delivery mismatch')
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def leg(r):
    check(r['v']=='CC-Core-42.1'and r['symbol']=='CC'and r['chain']=='1'and r['kind']=='direct'and not r['flag'])
    check(r['url']==E+'tx/'+r['tx']+'#eventlog'and r['pool']==P and r['pool_id']==ID and r['pool_url']=='https://app.uniswap.org/explore/pools/ethereum/'+ID)
    check(r['hook']==H and r['selector']=='0xf8ec6911' and r['entry']==r['payer']==r['recipient']==B)
    check(r['input']=='ETH'and r['input_token']=='0x'+'0'*40 and r['output']=='CC'and r['output_token']==T)
    check(r['protocol']=='Uniswap V4'and r['fee_ppm']=='0'and r['input_decimals']==r['output_decimals']=='18')
    check(all(r[i].startswith(r['order_call']+'.') for i in ['pm_swap','settle_call','burn_call']))
    logs=[int(r[i]) for i in ['log','split_log','return_log','other_log','received_log','burn_log','event_log']]
    check(logs==sorted(set(logs)))
    qty,cost,settled,back,tax,tip=[int(r[i]) for i in 'amount_raw paid_raw spent_raw returned_raw other_raw reward_raw'.split()]
    check(qty==int(r['burn_raw'])>0 and settled==int(r['submitted'])==cost+back+tax and cost>0)
    check(r['skim_bps']=='690' and r['return_bps']=='9000'and settled*690//10000==back+tax and (back+tax)*9000//10000==back)
    check(r['other_to']=='0xbd5a853f556f17eaf692a4925371f5bfe3dd40df'and int(r['net_cash_raw'])==settled+tip-back)
    check(int(r['budget'])==int(r['opening'])+int(r['same_block_income']))
    check(min(int(r['budget']),int(r['cap']))==int(r['slice'])==int(r['reserved'])+settled)
    check(int(r['reserved'])>=tip==int(r['flat_scaled'])+int(r['base_rate'])*int(r['gas_implied'])>0)
    check(int(r['block'])>=int(r['permitted_block'])==int(r['previous'])+int(r['delay_blocks']))
    with localcontext() as c:
        c.prec=85
        check(D(r['paid'])*10**18==cost and D(r['amount'])*10**18==qty)
        a,b=D(r['sqrt0']),D(r['sqrt1'])
        check(a>b>0 and D(r['before'])==D(2**192)/a**2 and D(r['after'])==D(2**192)/b**2)
        check(D(r['move_pct'])==((a/b)**2-1)*100)
    return dict(pool=P,poolId=ID,poolUrl=r['pool_url'],pos=int(r['log']),input='ETH',output='CC',paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    r=verified().get((e.get('id'),str(l.get('pos'))))
    check(r and s=='CC'and e['kind']=='direct'and e['block']==int(r['block'])and e['time']==r['utc']and e['url']==r['url']and l==leg(r))
def join(root,by):
    check(not by.get('CC',{}).get('events'))
    f=root/RUN;cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['start']==26229330 and cp['pool_id']==ID)
    for name,h in cp['sha'].items():check(hashlib.sha256((f/name).read_bytes()).hexdigest()==h)
    txs={i['tx']:i for i in records(f,'transactions')}
    m={(i['tx'],i['log']):i for i in records(f,'market') if i['assigned']=='True'}
    flow={(i['tx'],i['log']):i for i in records(f,'flow') if i['included']=='True'}
    bounds={i['tx']:i for i in records(f,'before')}
    check(all(i['net_residual']=='0'for i in records(f,'budgets')))
    out=[];paid=amount=0
    for z in records(f,'swaps'):
        h=z['tx'];t=txs.pop(h);q=m.pop((h,z['log']));y=flow.pop((h,z['burn_log']));c=flow.pop((h,z['received_log']));d=bounds.pop(h)
        check(all(z[k]==v for k,v in t.items()))
        check(q['hash']==z['hash']==y['hash']==c['hash'] and q['sender']==B)
        check(q['sqrt0']==z['sqrt0']and q['sqrt1']==z['sqrt1']and q['lp_fee_ppm']==z['fee_ppm'])
        check(y['sender']==B and y['recipient']=='0x'+'0'*40 and y['value_raw']==z['burn_raw']==c['value_raw'])
        check(c['sender']==P and c['recipient']==B and int(z['paid_raw'])==-int(q['delta0'])and z['amount_raw']==q['delta1'])
        check(d['lp0_growth_delta']==d['lp1_growth_delta']=='0'and d['pool_payment']==z['paid'])
        paid+=int(z['paid_raw']);amount+=int(z['amount_raw'])
        note=f"到账 #{z['received_log']}，销毁 #{z['burn_log']}，回购事件 #{z['event_log']}。实际兑换额已扣除 6.9% 的合约扣款，LP 费率为零。"
        if int(z['same_block_income']):note+=f"本块销售贡献当次预算的 {D(d['income_pct']):.2f}%。"
        if d['success']=='False':note+='按前一区块余额无法执行。'
        out.append(dict(id=h,time=z['utc'],block=int(z['block']),url=z['url'],label='合约回购并销毁',kind='direct',legs=[leg(z)],note=note))
    edges=list(records(f,'edges'))
    check(not txs and not m and not flow and not bounds and len(out)==cp['count'])
    check(sum(int(i['paid'])for i in edges)==paid and sum(int(i['amount'])for i in edges)==amount)
    check(edges[-1]['hash']==cp['hash']and int(edges[-1]['end'])==cp['end'])
    a='../'+RUN
    by['CC']=dict(symbol='CC',name='Credits Engine',chain='Ethereum',kind='direct',
        rule='销售所得和赎回划拨进入回购专账。距上次至少 25 块，单次预算不低于预留补偿的两倍时，任何人可调用。11 月一笔达到门槛后仍等了近 12 天。',
        path='只走官方 ETH / CC 池。图中金额是池内实际参与兑换的 ETH。6.9% 扣款另算，其中 90% 返回执行合约，10% 给平台。未观察到 LP 交易费。',
        destination='CC 由池管理器直接付给 Core，同笔销毁。事件末项是给调用人的 ETH 补偿。',
        scope='以太坊，2026-10-19 部署至 '+cp['through'].replace('T',' ')[:19]+' UTC。仅限这一入口，近期样本稀少，可手动更新，未启用监控。',
        actors=[dict(label=n,address=v,url=E+'address/'+v+'#code') for n,v in [('付款与销毁',B),('目标代币',T),('池扣款合约',H),('池管理器',P)]],
        source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=out)
