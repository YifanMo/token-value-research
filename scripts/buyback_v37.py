"""ELCAS. The two direct buyers share one ETH pool. Inventory never increases the AMM output."""
import hashlib,json
from decimal import Decimal as D,localcontext
from pathlib import Path
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T032002Z-37/paths/elcas/'
E='https://robinhoodchain.blockscout.com/'
U='0x8366a39cc670b4001a1121b8f6a443a643e40951'
ID='0xa12c7c302be7c5c450116b6a471ac1ad59c3005c61cf3f7bf639e396301497fa'
START='0xc10827df9d5d90329814e753ce3436029ec7e9b208aa078a1ea3c009d88c75ab'
TARGET='0xe73f12d9d81ff6b11c1d0261f440c2ea4c400e18'
V3='0x022f5942dd4bc3eabbcbab9cf02b4c38281ce964'
OLD='0xb652489fd7c54fae145afa91300be1c31832988f'
ZERO='0x'+'0'*40
DEAD=ZERO[:-4]+'dead'
def tx(h):return E+'tx/'+h
def check(ok):
    if not ok:raise ValueError('ELCAS: invalid buyer or pool evidence')
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l,s):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(s=='ELCAS' and z and e['kind']=='direct' and e['url']==z['url']==tx(e['id']) and e['block']==int(z['block']) and e['time']==z['utc'])
    check(l==leg(z))
def leg(z):
    check(z['chain']=='4663' and z['kind']=='direct' and z['payer']==z['entry']==z['recipient']in (V3,OLD) and z['to']==DEAD)
    check(z['version']==('E37-v1-old'if z['payer']==OLD else'E37-v1-v3'))
    check(z['selector']=='0x89afcb44' and z['input']=='ETH' and z['output']=='ELCAS' and z['input_token']==ZERO and z['output_token']==TARGET)
    check(z['pool']==U and z['pool_id']==ID and z['pool_url']==tx(START)+'?tab=logs&poolId='+ID)
    check(int(z['log'])<int(z['fee_log'])<int(z['hook_log'])<int(z['receipt_log'])<int(z['dead_log'])<int(z['buyback_log']))
    check((int(z['previous_block']),int(z['previous_log']))<(int(z['block']),int(z['log'])))
    paid=int(z['paid_raw']);gross=int(z['amount_raw']);net=int(z['received_raw'])
    check(paid>0 and net==gross-gross//100-gross*3//100>0 and net+int(z['stock_raw'])==int(z['dead_raw']))
    check(int(z['protocol_raw'])==gross//100 and int(z['tax_raw'])==gross*3//100 and int(z['stock_raw'])>=0)
    with localcontext()as c:
        c.prec=90
        check(D(z['paid'])*10**18==paid and D(z['amount'])*10**18==gross and D(z['received'])*10**18==net)
        p,q=(D(2**192)/D(z[k])**2 for k in ['sqrt0','sqrt1'])
        check(q>p and abs(p-D(z['before']))<D('1e-58')and abs(q-D(z['after']))<D('1e-58') and abs((q/p-1)*100-D(z['move_pct']))<D('1e-58'))
    return dict(pool=U,poolId=ID,poolUrl=z['pool_url'],pos=int(z['log']),input='ETH',output='ELCAS',paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==4663 and cp['start']==96781248 and cp['end']==143800867)
    for k,h in cp['sha'].items():check(hashlib.sha256((f/k).read_bytes()).hexdigest()==h)
    orders={i['tx']:i for i in records(f,'transactions')}
    calls={i['tx']:i for i in records(f,'calls')if i['kind']=='direct'}
    credits={(i['tx'],i['log']):i for i in records(f,'inventory')}
    timing={i['tx']:i for d in ('legacy','v3') for i in records(f/d,'cash')if i['kind']=='direct'}
    events=[]
    for z in records(f,'swaps'):
        h=z['tx'];o=orders.pop(h)
        check(all(z[k]==v for k,v in o.items())and o['url']==tx(h)and calls.pop(h)==o)
        x=credits[h,z['receipt_log']];y=credits[h,z['dead_log']]
        check(x['sender']==U and x['recipient']==y['sender']==z['payer'] and y['recipient']==DEAD)
        check(x['raw']==z['received_raw']and y['raw']==z['dead_raw'] and x['hash']==y['hash']==z['hash'] and x['before']==z['stock_raw'] and y['after']=='0')
        name='旧版'if z['payer']==OLD else'V3'
        note=f"{name} 付 {z['paid']} ETH。池端 {z['amount']} ELCAS，扣费后新到账 {z['received']}。"
        if int(z['stock_raw']):note+=f"另有旧库存 {z['stock']}，合计 {z['dead']} 转到 0xdead。"
        lag=timing.pop(h)['seconds_last']
        note+=f'最近一笔已核拨款早 {lag} 秒。' if lag else '付款来自同笔换币，没有独立的提前拨款记录。'
        events.append(dict(id=h,block=int(o['block']),time=o['utc'],kind='direct',url=tx(h),label='直接买入 · '+name,note=note,legs=[leg(z)]))
    check(not orders and not calls and len(events)==cp['tx'])
    return events
def join(root,by):
    check(not by.get('ELCAS',{}).get('events'))
    f=root/RUN;base='../'+RUN
    by['ELCAS']=dict(symbol='ELCAS',name='EL-Casino',kind='direct',chain='Robinhood Chain',
        rule='任何人都能触发。旧版和 V3 都先归集 ETH，V3 还会给调用人奖励。两版可并存，合约没有固定执行时间。',
        path='两个执行合约都在同一个 Uniswap V4 池用 ETH 买入 ELCAS。按共享管理器和池 ID 定位。图和成交量展示池端毛额。',
        destination='扣除 1% 和 3% 两笔费用，余款随旧库存一起转入 0xdead。旧币不计入买入量，转入该地址也不能证明代币总供应下降。',
        scope='2026-10-24 12:59:03 至 12-22 03:02:34 UTC。旧版 13 笔，V3 自 10-28 部署后 9 笔。剔除 3 次纯库存、3 次空调用。未启用监控。',
        actors=[dict(label=k,address=a,url=E+'address/'+a)for k,a in [('旧执行合约',OLD),('V3 执行合约',V3),('共享合约',U),('ELCAS',TARGET),('收币地址',DEAD)]],
        channels=[dict(name=name,guide=base+folder+'/图解.md',chart=base+folder+'/scatter.html')for folder,name in [('legacy','旧版'),('v3','V3')]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=evidence(f))
