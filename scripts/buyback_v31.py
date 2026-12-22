"""Direct FWA purchases. The V4 hook's reverse swaps are excluded from positive volume."""
import hashlib,json
from decimal import Decimal as D,localcontext
from functools import lru_cache
from itertools import groupby
from pathlib import Path
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T001938Z-31/paths/fwa/'
F='0xa0df17b5ac76ababa36e1450e2cbcd18a620c845'
B='0xaba91665cdf921f0f6b33a099337336b324c9793'
H='0x2c67eba8a50af0db5fba55f725247a75cbda6444'
V='0x000000000004444c5dc75cb358380d2e3de08a90'
PID='0x230ecd3c25b44af30db59c15f70df7794eb13f67a200f230b7400daa96fe804d'
POOL='https://app.uniswap.org/explore/pools/ethereum/'+PID
def check(ok):
    if not ok:raise ValueError('FWA buyback, pool, transfer or real state mismatch')
def tx(h):return 'https://etherscan.io/tx/'+h+'#eventlog'
@lru_cache(maxsize=1)
def proofs():
    return {(s['tx'],s['log']):(s['utc'],int(s['block']),s['paid'],s['amount'],s['before'],s['after'],float(s['move_pct'])) for s in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l):
    check(e['kind']=='direct'and e['url']==tx(e['id'])and not l.get('poolInputs'))
    check(l['pool']==V and l.get('poolId')==PID and l['poolUrl']==POOL and l['input']=='ETH'and l['output']=='FWA')
    check(proofs().get((e['id'],str(l.get('pos'))))==(e['time'],e['block'],l['paid'],l['amount'],l.get('before'),l.get('after'),l.get('move')))
def leg(s,b):
    a={'V1':F,'V2':B}.get(s['version'])
    check(a and a==s['payer']==s['receiver']and s['kind']=='direct'and s['chain']=='1'and s['url']==tx(s['tx']))
    check(s['input']=='ETH'and s['input_token']=='0x'+'0'*40 and s['output']=='FWA'and s['output_token']==F)
    check(s['pool']==V and s['pool_id']==PID and s['pool_url']==POOL and s['hook']==H and s['fee_ppm']=='0')
    check(int(s['log'])<int(s['credit_log'])<int(s['event']) and s['block']==b['block']and s['version']==b['version'])
    offset=int(b['burn_offset'])
    check(offset==(21219209012317356423231 if s['tx']=='0x938c06d4b57e805e3ff91a5d834e3d33372d39472860d8ceccd60a44f864e097' else 0))
    check(b['token0']==b['token1']and s['burned_raw']==b['burn_tx'])
    check(int(b['eth0'])+int(b['inferred_credit'])-int(b['eth1'])==int(s['paid_raw'])+int(s['tip_raw'])==int(s['slice_raw']))
    check(int(b['supply0'])-int(b['supply1'])==int(b['burn_block'])+offset)
    gross=int(s['gross_raw']);net=int(s['net_raw'])
    check(gross-net==int(s['hook_fee_raw'])==(gross//100 if a==B else 0))
    check((int(s['log'])<int(s['fee_sale'])<int(s['credit_log']))if a==B else not s['fee_sale'])
    check(net==sum(int(s[k+'_raw'])for k in ('purchaser','depositor','burned'))>0)
    with localcontext()as c:
        c.prec=90
        check(D(s['amount'])*10**18==gross and D(s['paid'])*10**18==int(s['paid_raw'])>0 and D(s['net'])*10**18==net)
        p0,p1=[D(2**192)/int(s[k])**2 for k in ('sqrt0','sqrt1')]
        check(abs(D(s['before'])-p0)<D('1e-36')and abs(D(s['after'])-p1)<D('1e-36')and abs((p1/p0-1)*100-D(s['move_pct']))<D('1e-36'))
    return dict(pool=V,poolId=PID,poolUrl=POOL,pos=int(s['log']),input='ETH',output='FWA',paid=s['paid'],amount=s['amount'],before=s['before'],after=s['after'],move=float(s['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['rule']==hashlib.sha256((f/'rule.json').read_bytes()).hexdigest())
    for k,v in cp['sha'].items():check(hashlib.sha256((f/(k+'.csv')).read_bytes()).hexdigest()==v)
    ev=[];bal=records(f,'balance');orders=records(f,'transactions')
    for h,rows in groupby(records(f,'swaps'),lambda s:s['tx']):
        order=next(orders);ls=list(rows)
        check(h==order['tx']and len(ls)==int(order['legs']) and order['kind']=='direct')
        check(all(len({s[k] for s in ls})==1 and order[k]==ls[0][k]for k in ('utc','block','block_hash','tx','url')))
        legs=[];notes=[]
        for s in ls:
            b=next(bal);check((b['tx'],b['log'])==(s['tx'],s['log']))
            legs.append(leg(s,b))
            detail=f"{s['version']} 买入日志 {s['log']}，实收 {s['net']} FWA（日志 {s['credit_log']}），销毁 {s['burned']}。"
            if s['fee_sale']:detail+=f"手续费卖回见 {s['fee_sale']}，卖回后相对买入前变化 {float(s['final_move_pct']):+.6g}%。"
            notes.append(detail)
        ev.append(dict(id=h,time=order['utc'],block=int(order['block']),url=tx(h),kind='direct',label='直接回购 · '+order['versions'].replace('|',' + '),note=' '.join(notes),legs=legs))
    check(not next(orders,None) and not next(bal,None)and len(ev)==cp['full']['tx']and sum(len(x['legs'])for x in ev)==cp['full']['legs'])
    return ev
def join(root,by):
    check('FWA'not in by)
    base='../'+RUN;f=root/RUN
    by['FWA']=dict(symbol='FWA',name='Fake World Assets',kind='direct',chain='Ethereum',
        rule='任何人可触发买入。两代执行合约各自每块最多执行一次，每次最多取 1 ETH，先扣 0.5% 调用奖励。可用预算和实际触发时点分开核对。',
        path='两代都在同一座 Uniswap V4 池用 ETH 换 FWA。图上按买入腿的相邻价格计算，数量为池端毛额。V2 的 Hook 扣下 1% 并立刻卖回，反向成交不重复计入。',
        destination='执行合约按当时规则分配给两类奖励账户并销毁余量。12 月 1 日主协议转向新入口，原 V2 继续接收子池费用，实收全部销毁。',
        scope='2026-07-16 至 12-22 00:03:35 UTC。两代共用一池，8 个哈希各有两次买入。另一个入口 0xfee0… 的成交暂未计入。已排除用户结算和领奖。近期有成交，未启用监控。',
        actors=[dict(label=k,address=a,url='https://etherscan.io/address/'+a+'#code')for k,a in [('V1 代币与执行',F),('V2 回购',B),('池钩子',H),('池管理器',V)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',
        channels=[dict(name=v,guide=base+v+'/图解.md',chart=base+v+'/scatter.html')for v in ('v1','v2')],changes=list(records(f,'changes')),events=evidence(f))
