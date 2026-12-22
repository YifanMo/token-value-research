"""OLY. One paid native ETH leg after successful-call, token, burn, reward and PoolKey reconciliation."""
import hashlib,json
from pathlib import Path
from decimal import Decimal as D,localcontext
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T084412Z-41/paths/oly/'
E='https://etherscan.io/'
B='0x04d414559ca346e002ab39ea2884142e44cabe57'
T='0x114c7f70be175b1c5a1740eabb8d33bb6dc8b675'
M='0x1fcffcd9842e8e5834ab13a1309116425bb7d236'
R='0x4c82d1fbfe28c977cbb58d8c7ff8fcf9f70a2cca'
H='0x8301a6b5ef08596e7455a6595502512298b31fcc'
P='0x000000000004444c5dc75cb358380d2e3de08a90'
ID='0xddf0d866aead57acd0f1e78094eaf2fe480f63452f64a70cad02ec238ece81bb'
def check(ok):
    if not ok:raise ValueError('OLY order, successful payment, pool key, price or burn mismatch')
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def leg(r):
    check(r['v'] in ('OLY-v4-41.1','OLY-v4-41.2') and r['symbol']=='OLY'and r['chain']=='1'and r['kind']=='direct'and not r['flag'])
    check(r['url']==E+'tx/'+r['tx']+'#eventlog'and r['pool']==P and r['pool_id']==ID and r['pool_url']=='https://app.uniswap.org/explore/pools/ethereum/'+ID)
    check(r['manager']==M and r['router']==R and r['hook']==H and r['selector']=='0x7ff2e46e' and r['entry']==r['payer']==r['recipient']==B)
    check(r['input']=='ETH'and r['input_token']=='0x'+'0'*40 and r['output']=='OLY'and r['output_token']==T)
    check(r['protocol']=='Uniswap V4'and r['fee_ppm']=='10000'and r['input_decimals']==r['output_decimals']=='18')
    check(all(r[i].startswith(r['order']+'.') for i in ['swap_call','pay_call','tip_call']))
    logs=[int(r[i])for i in ['log','received_log','burn_log','burn_event','event_log']]
    check(logs==sorted(set(logs)))
    amount,paid,gross,cap,cash,rate,limit,unused,tip,burn,inventory=[int(r[k])for k in 'amount_raw paid_raw gross_raw cap_raw cash_raw rate limit_raw unused_raw reward_raw burn_raw inventory_raw'.split()]
    check(amount>0 and burn==amount+inventory and inventory>=0 and 0<paid<=limit and gross==min(cap,cash))
    check(int(r['unix'])>=int(r['prev_buy'])+int(r['cooldown']))
    check(0<=rate<10**18 and limit==gross-gross*rate//10**18 and unused==limit-paid and tip==(gross-limit)*paid//limit)
    with localcontext() as ctx:
        ctx.prec=85
        check(D(r['paid'])*10**18==paid and D(r['amount'])*10**18==amount)
        a,b=D(r['sqrt0']),D(r['sqrt1'])
        check(a>b>0 and D(r['before'])==D(2**192)/a**2 and D(r['after'])==D(2**192)/b**2)
        check(D(r['move_pct'])==((a/b)**2-1)*100)
    return dict(pool=P,poolId=ID,poolUrl=r['pool_url'],pos=int(r['log']),input='ETH',output='OLY',paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(z and s=='OLY'and e['kind']=='direct'and e['block']==int(z['block'])and e['time']==z['utc']and e['url']==z['url']and l==leg(z))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['start']==25851623 and cp['pool_id']==ID)
    for name,h in cp['sha'].items():check(hashlib.sha256((f/name).read_bytes()).hexdigest()==h)
    txs={i['tx']:i for i in records(f,'transactions')}
    m={(i['tx'],i['log']):i for i in records(f,'market') if i['assigned']=='True'}
    a={i['tx']:i for i in records(f,'attempts') if i['successful']=='True'}
    burns={(i['tx'],i['log']):i for i in records(f,'supply')if i['action']=='buy_and_burn'}
    check(all(i['tx']not in txs for i in records(f,'otherBurn')))
    events=[];total=0;paid=0
    for z in records(f,'swaps'):
        h=z['tx'];t=txs.pop(h);q=m.pop((h,z['log']));w=a.pop(h);y=burns.pop((h,z['burn_log']))
        check(all(z[k]==v for k,v in t.items()))
        check(q['hash']==z['hash']==y['hash']and q['pool']==P and q['pool_id']==ID and q['sender']==R)
        check(q['sqrt0']==z['sqrt0']and q['sqrt1']==z['sqrt1'] and q['fee']==z['fee_ppm'])
        check(y['sender']==B and y['recipient']=='0x'+'0'*40 and y['value_raw']==z['burn_raw'])
        check(int(z['paid_raw'])==-int(q['delta0'])==int(w['amount_raw'])and z['amount_raw']==q['delta1']==w['preview_raw']and int(w['minimum_raw'])<=int(w['preview_raw']))
        total+=int(z['burn_raw']);paid+=int(z['paid_raw'])
        note=f"到账 #{z['received_log']}，销毁 #{z['burn_log']}，回购事件 #{z['event_log']}。"
        if int(w['n'])>1:note+=f"前 {int(w['n'])-1} 次尝试回滚，仅记最终成交。"
        if z['block']=='25889686':note+='同一区块先改间隔和上限，按前块参数无法预知。'
        elif z['delay']:note+=f"距最早允许执行时间 {z['delay']} 秒。"
        events.append(dict(id=h,time=z['utc'],block=int(z['block']),url=z['url'],label='ETH 回购并销毁',kind='direct',legs=[leg(z)],note=note))
    edges=list(records(f,'edges'))
    check(not txs and not m and not a and not burns and len(events)==cp['count'])
    check(sum(int(j['retired'])for j in edges)==total and sum(int(j['spent'])for j in edges)==paid)
    check(edges[-1]['hash']==cp['hash']and int(edges[-1]['end'])==cp['end'])
    return cp,events
def join(root,by):
    check(not by.get('OLY',{}).get('events'))
    f=root/RUN;cp,events=evidence(f)
    a='../'+RUN
    by['OLY']=dict(symbol='OLY',name='OLY',chain='Ethereum',kind='direct',
        rule='任何人可在冷却结束后调用。最近配置为 12 小时、每次最多 0.1 ETH，先扣调用奖励。管理员可调整。若收币不足，下调至上次的 75% 重试。',
        path='从启动合约读取池键，经路由用 ETH 买 OLY。图中为该 Uniswap V4 池实际结算的 ETH，扣除了奖励，排除了回滚尝试。',
        destination='付款合约同笔收到并销毁 OLY。12 月 18 日拍卖合约销毁的 6 亿枚来自库存，不计入回购。',
        scope='以太坊该入口自部署至 '+cp['through'].replace('T',' ')[:19]+' UTC，共 '+str(len(events))+' 笔。只核实此池，可手动更新，尚未启用监控。',
        actors=[dict(label=n,address=v,url=E+'address/'+v+'#code') for n,v in [('付款与销毁',B),('启动合约',M),('目标代币',T),('池管理器',P)]],
        source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=events)
