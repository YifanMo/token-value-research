"""HEDGE attribution: exact user, manager, pool key, direction, payment and net balance proof."""
import hashlib,json
from decimal import Decimal as D,localcontext
from pathlib import Path
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T022317Z-35/paths/hedge/'
E='https://robinhoodchain.blockscout.com/'
H='0xbf5f103d1dbe47d90f06b7c1c3c1580bf9350e27'
W='0xb5c9e27f50599687ed141abe337414b79061489b'
U='0x8366a39cc670b4001a1121b8f6a443a643e40951'
ID='0xc5c73a17f81e15c4d9b076601476bbf751e0ab51a6eb7262da1b58e2913723be'
START='0x6b7493985670043ccfd5e8eb18e64b4515f2200d73b6152d988cefe87eaa5803'
TARGET='0x3f9108a3beca998c14c6dda822a7e8eaeb88e20d'
NVDA='0xd0601ce157db5bdc3162bbac2a2c8af5320d9eec'
OP='0x72c2065335b2376937813a8e3a0b630aececc639'
MODULE='0xae6359dc06d760cc9650764a3dc231edb004df7b'
def tx(h):return E+'tx/'+h
def check(ok):
    if not ok:raise ValueError('HEDGE: invalid buyer or pool evidence')
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l,s):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(s=='HEDGE' and z and e['kind']=='direct' and e['url']==z['url']==tx(e['id']) and e['block']==int(z['block']) and e['time']==z['utc'])
    check(l==leg(z))
def leg(z):
    check(z['chain']=='4663' and z['kind']=='direct' and z['payer']==z['entry']==H and z['recipient']==W and z['initiator']==OP)
    check(z['selector']=='0x97975c75' and z['input']=='NVDA' and z['output']=='HEDGE' and z['input_token']==NVDA and z['output_token']==TARGET)
    check(z['pool']==U and z['pool_id']==ID and z['pool_url']==tx(START)+'?tab=logs&poolId='+ID)
    check(int(z['log'])<int(z['fee_log'])<int(z['hook_log'])<int(z['payment_log'])<int(z['receipt_log'])<int(z['buyback_log']))
    check((int(z['previous_block']),int(z['previous_log']))<(int(z['block']),int(z['log'])))
    paid=int(z['paid_raw']);gross=int(z['amount_raw']);net=int(z['received_raw'])
    check(int(z['cash_before'])-int(z['cash_after'])==paid==int(z['payment_raw'])>0)
    check(int(z['safe_after'])-int(z['safe_before'])==net==gross-gross//100-gross*333//10000>0)
    check(int(z['protocol_raw'])==gross//100 and int(z['tax_raw'])==gross*333//10000 and net>=int(z['min_out'])>=paid*int(z['lower_rate'])//10**18)
    with localcontext()as c:
        c.prec=90
        check(D(z['paid'])*10**18==paid and D(z['amount'])*10**18==gross and D(z['received'])*10**18==net)
        p,q=(D(z[k])**2/D(2**192)for k in ['sqrt0','sqrt1'])
        check(q>p and abs(p-D(z['before']))<D('1e-41')and abs(q-D(z['after']))<D('1e-41') and abs((q/p-1)*100-D(z['move_pct']))<D('1e-41'))
    return dict(pool=U,poolId=ID,poolUrl=z['pool_url'],pos=int(z['log']),input='NVDA',output='HEDGE',paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==4663 and cp['start']==93920071 and cp['end']==143773815)
    for k,h in cp['sha'].items():check(hashlib.sha256((f/k).read_bytes()).hexdigest()==h)
    orders={i['tx']:i for i in records(f,'transactions')}
    cash={(i['tx'],i['log']):i for i in records(f,'funds')}
    credits={(i['tx'],i['log']):i for i in records(f,'inventory')}
    groups={i['tx']:i for i in records(f,'grouped')}
    events=[]
    for z in records(f,'swaps'):
        h=z['tx'];o=orders.pop(h)
        check(all(z[k]==v for k,v in o.items())and o['url']==tx(h))
        x=cash[h,z['payment_log']];y=credits[h,z['receipt_log']]
        check(x['sender']==H and x['recipient']==U and y['sender']==U and y['recipient']==W)
        check(y['raw']==z['received_raw']and x['raw']==z['paid_raw'] and x['hash']==y['hash']==z['hash'])
        note=f"执行合约付出 {z['paid']} NVDA。池子交付 {z['amount']} HEDGE，扣费后多签收到 {z['received']}。"
        g=groups.pop(h,None)
        if g and g['unique_exact']=='1':note+=f"同额拨款早 {g['seconds_from_last']} 秒。"
        elif z['flag']:note+='本次含同笔领取。'
        events.append(dict(id=h,block=int(o['block']),time=o['utc'],kind='direct',url=tx(h),label='直接买入 · HEDGE',note=note,legs=[leg(z)]))
    check(not orders and not groups and len(events)==cp['tx'])
    return events
def join(root,by):
    check(not by.get('HEDGE',{}).get('events'))
    f=root/RUN;base='../'+RUN
    by['HEDGE']=dict(symbol='HEDGE',name='Hedgehood',kind='direct',chain='Robinhood Chain',
        rule='多签指定执行人。首日最短间隔从 10 分钟调至 1 小时。拨款额度按小时恢复。满足条件后仍需执行人发起，实际时刻可能晚很多。',
        path='执行合约支付链上 NVDA，在固定的 Uniswap V4 池买入 HEDGE。共享合约与池 ID 一起定位。图表使用池端毛额，NVDA 以代币计量。',
        destination='池子从 HEDGE 端扣 1% 手续费和 3.33% 创建人税，余款给多签。多签后续转出和普通划入另列，未据此推算销毁或卖出。',
        scope='2026-10-21 02:03:49 至 12-22 02:10:28 UTC。1 池，756 笔，11 月复核 370 笔。执行器按部署字节码复核，完整源码缺失。未启用监控。',
        actors=[dict(label=k,address=a,url=E+'address/'+a)for k,a in [('执行合约',H),('多签',W),('拨款模块',MODULE),('共享合约',U),('HEDGE',TARGET)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=evidence(f))
