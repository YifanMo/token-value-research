"""USOCKS. Count the call-scoped protocol purchase only. Account for credits, burn and inventory separately."""
import hashlib,json
from pathlib import Path
from decimal import Decimal as D,localcontext
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T100922Z-45/paths/usocks/'
T='0x2e43e18a19ae896c6f8657ca6285b9672f67f7d2'
R='0x8931ae11800eef5c3e2046f9dcb5b0e98579c495'
H='0xa7000cd989eacf2a2d08368eef79167e62266ac0'
P='0x000000000004444c5dc75cb358380d2e3de08a90'
ID='0x18adf6fa633dfadb0aaa108b5773f9a878b293ee180c6b7da8db9a3f88c3bfcf'
E='https://etherscan.io/'
def check(v):
    if not v:raise ValueError('USOCKS payment, market, withdrawal, or burn mismatch')
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def leg(r):
    check(r['v']=='USOCKS-45.1'and r['symbol']=='USOCKS'and r['chain']=='1'and r['kind']=='direct'and not r['flag'])
    check(r['url']==E+'tx/'+r['tx']+'#eventlog'and r['pool']==P and r['pool_id']==ID and r['pool_url']=='https://app.uniswap.org/explore/pools/ethereum/'+ID)
    check(r['router']==R and r['hook']==H and r['entry']==r['payer']==r['recipient']==T and r['trigger_name'] in ('claim','claimBatch','executeBuyback','recordSell','transfer','transferFrom','burn'))
    check(r['input']=='ETH'and r['input_token']=='0x'+'0'*40 and r['output']=='USOCKS'and r['output_token']==T)
    check(r['protocol']=='Uniswap V4'and r['fee_ppm']=='20000'and r['input_decimals']==r['output_decimals']=='18')
    check(all(r[i].startswith(r['callback']+'.')for i in ['pm_swap','payment_call','take_call']))
    check(r['callback'].startswith(r['route_call']+'.')and r['route_call'].startswith(r['order_call']+'.'))
    logs=[int(r[i])for i in ['log','received_log','report_log','burn_log','event_log']]
    check(logs==sorted(set(logs)))
    qty,cost,previous,increment=map(int,(r['amount_raw'],r['paid_raw'],r['prior_tx_balance'],r['current_tx_contribution']))
    check(qty==int(r['burn_raw'])>0 and cost==previous+increment>0 and min(previous,increment,int(r['inventory_raw']))>=0)
    check(int(r['sqrt0'])>int(r['sqrt1'])>=int(r['limit'])>0)
    with localcontext() as c:
        c.prec=85
        check(D(r['paid'])*10**18==cost and D(r['amount'])*10**18==qty)
        a,b=D(r['sqrt0']),D(r['sqrt1'])
        check(D(r['before'])==D(2**192)/a**2 and D(r['after'])==D(2**192)/b**2)
        check(D(r['move_pct'])==((a/b)**2-1)*100)
    return dict(pool=P,poolId=ID,poolUrl=r['pool_url'],pos=int(r['log']),input='ETH',output='USOCKS',paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    r=verified().get((e.get('id'),str(l.get('pos'))))
    check(r and s=='USOCKS'and e['kind']=='direct'and e['block']==int(r['block'])and e['time']==r['utc']and e['url']==r['url']and l==leg(r))
def join(root,by):
    check(not by.get('USOCKS',{}).get('events'))
    f=root/RUN;cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['pool_id']==ID and cp['rule']=='USOCKS-45.1')
    for name,h in cp['sha'].items():check(hashlib.sha256((f/name).read_bytes()).hexdigest()==h)
    txs={i['tx']:i for i in records(f,'transactions')}
    m={(i['tx'],i['log']):i for i in records(f,'market') if i['assigned']=='True'}
    flow={(i['tx'],i['log']):i for i in records(f,'flow')if i['kind']!='external'}
    claims={(i['tx'],i['log']):i for i in records(f,'ledger')if i['kind']=='BuybackExecuted'}
    out=[];paid=amount=0
    for z in records(f,'swaps'):
        h=z['tx'];t=txs.pop(h);q=m.pop((h,z['log']));y=flow.pop((h,z['burn_log']));c=flow.pop((h,z['received_log']));d=claims.pop((h,z['event_log']))
        check(all(z[k]==v for k,v in t.items()))
        check(q['hash']==z['hash']==y['hash']==c['hash']==d['hash'] and q['sender']==R)
        check(q['sqrt0']==z['sqrt0']and q['sqrt1']==z['sqrt1']and q['lp_fee_ppm']==z['fee_ppm'])
        check(y['sender']==T and y['recipient']=='0x'+'0'*40 and y['value_raw']==z['burn_raw'] and y['after']==c['before'])
        check(c['value_raw']==z['amount_raw']and c['before']==z['inventory_raw'] and c['sender']==P and c['recipient']==T)
        check(int(z['paid_raw'])==-int(q['delta0'])and z['amount_raw']==q['delta1'])
        check(int(d['delta'])==-int(z['paid_raw'])and d['before']==z['paid_raw']and d['after']=='0')
        paid+=int(z['paid_raw']);amount+=int(z['amount_raw'])
        note=f"{z['trigger_name']} 触发，到账 #{z['received_log']}，销毁 #{z['burn_log']}，回购事件 #{z['event_log']}。"
        if int(z['reverse']):note+=f"另有 {z['reverse']} 次反向成交未计入。"
        if int(z['other_buys']):note+='同笔其他买入也未计入。'
        if int(z['inventory_raw']):note+='旧库存保留。'
        out.append(dict(id=h,time=z['utc'],block=int(z['block']),url=z['url'],label='回购并销毁本次到账量',kind='direct',legs=[leg(z)],note=note))
    edges=list(records(f,'edges'))
    check(not txs and not m and not flow and not claims and len(out)==cp['count'])
    check(sum(int(i['paid'])for i in edges)==paid and sum(int(i['amount'])for i in edges)==amount)
    check(edges[-1]['hash']==cp['hash']and int(edges[-1]['end'])==cp['end'])
    a='../'+RUN
    by['USOCKS']=dict(symbol='USOCKS',name='usocks',chain='Ethereum',kind='direct',
        rule='通常从已分配费用中提取约 2%，没有奖励权重时可增加。销毁 NFT 时未领的奖励也能转入预算。任何人可触发，领取或卖出也可能触发。',
        path='代币合约把待用 ETH 交给市场合约，在 ETH / usocks 的 2% 池买入。核对付款和池内成交。同笔卖出、费用换汇、延期和库存转入均不计入。',
        destination='代币合约只销毁本次收到的 usocks。独立转入的旧库存保留。分红、费用入账和成交可能发生在不同月份。',
        scope='以太坊，2026-08-12 建池至 '+cp['through'].replace('T',' ')[:19]+' UTC。11 月未见回购。市场路由源码未完整取得，已核内部调用。手动更新，未启用监控。',
        actors=[dict(label=n,address=v,url=E+'address/'+v+'#code') for n,v in [('代币与付款',T),('市场路由',R),('池规则',H),('池管理器',P),('费用归集','0xf940d9fcc421b91a594950bca0d6400d8c9be65f')]],
        source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=out)
