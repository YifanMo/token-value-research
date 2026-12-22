"""Robinhood Chain. Only proof-bound AMM buys qualify, with gross swaps separate from receipts."""
import hashlib,json
from decimal import Decimal as D,localcontext
from pathlib import Path
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T014658Z-34/paths/'
E='https://robinhoodchain.blockscout.com/'
A='0xd6bf871252d442c1ebbc94333f60e1823ef44ce7'
V='0x81af43b4a865633cd16c9758569cdb5846c54caf'
W='0x71bb2cc5be1599aacd36080321f1b781a46fd1d9'
U='0x8366a39cc670b4001a1121b8f6a443a643e40951'
PID='0xf40adb78665275f2cdd62e06fc29d0a892c359790017612d198086ac6cd392ef'
INIT='0x91bd9b272a92b73c854a275aa7712c7c4de7abf331e3d4c01f3bb80fa4df8c12'
HOOK='0xe5e702641ea86f4ae6cc3cdaed2b886f976be044'
ZERO='0x'+'0'*40
USDG='0x5fc5360d0400a0fd4f2af552add042d716f1d168'
TOKEN={'ARROWFARM':'0x416d0c4b431cfa33b4a4974e3dfc9f5089137148','PACKD':'0x853e1a36876cc4538be636b78e7b2bd0aabc0ded'}
def link(h):return E+'tx/'+h
def addr(a):return E+'address/'+a
def require(ok):
    if not ok:raise ValueError('Robinhood Chain buyback: missing transaction, amount, attribution or pool proof')
@lru_cache(maxsize=2)
def proofs(symbol):
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN/symbol.lower(),'swaps')}
def check_leg(e,l,symbol):
    require(symbol in TOKEN)
    q=proofs(symbol).get((e.get('id'),str(l.get('pos'))))
    require(q and q['url']==e['url']==link(e['id']) and e['kind']=='direct' and e['block']==int(q['block'])and e['time']==q['utc'])
    require(l==leg(q,symbol))
def leg(q,s):
    ar=s=='ARROWFARM'
    require(q['chain']=='4663'and q['kind']=='direct'and q['output']==s and q['output_token']==TOKEN[s])
    require(q['pool']==(V if ar else U)and q['pool_id']==(''if ar else PID))
    require(q['input']==('USDG'if ar else'ETH')and q['input_token']==(USDG if ar else ZERO))
    require(q['pool_url']==(addr(V)if ar else link(INIT)+'?tab=logs&poolId='+PID))
    require(q['payer']==q['recipient']==(A if ar else W))
    x=int(q['paid_raw']);g=int(q['amount_raw']);r=int(q['received_raw'])
    with localcontext()as c:
        c.prec=90
        require(D(q['paid'])*10**(6 if ar else 18)==x>0 and D(q['amount'])*10**18==g>0)
        require(int(q['previous_block'])<int(q['block'])or int(q['previous_block'])==int(q['block'])and int(q['previous_log'])<int(q['log']))
        def price(v):return D(v)**2*10**12/D(2**192)if ar else D(2**192)/D(v)**2
        b,a=[price(q[n])for n in ['sqrt0','sqrt1']]
        require(a>b and abs(b-D(q['before']))<D('1e-41') and abs(a-D(q['after']))<D('1e-41') and abs((a/b-1)*100-D(q['move_pct']))<D('1e-41'))
    if ar:
        require(q['entry']==A and q['final']==ZERO and q['selector']=='0x2238eee5' and q['payment_token']=='WETH')
        require(int(q['payment_log'])<int(q['log'])<int(q['credit_log'])<int(q['buyback_log'])<int(q['burn_log'])<int(q['receipt_log']))
        require(int(q['balance0'])-int(q['balance1'])==int(q['payment_raw'])>0 and r==g==int(q['burn_raw'])-int(q['inventory_raw']))
    else:
        require(q['initiator']==W and q['payment_token']=='ETH'and q['selector']in ('0x3593564c','0x5f575529'))
        require(int(q['payment_raw'])-int(q['unallocated_raw'])==x and int(q['unallocated_raw'])>=0)
        require(int(q['log'])<int(q['fee_log'])<int(q['hook_log'])<int(q['credit_log']))
        require(int(q['balance1'])-int(q['balance0'])==r==g-int(q['hook_raw'])-int(q['tax_raw'])>0 and int(q['hook_raw'])==g//100 and int(q['tax_raw'])==g*3//100)
    z=dict(pool=q['pool'],poolUrl=q['pool_url'],pos=int(q['log']),input=q['input'],output=s,paid=q['paid'],amount=q['amount'],before=q['before'],after=q['after'],move=float(q['move_pct']))
    if not ar:z['poolId']=PID
    return z
def evidence(f,s):
    cp=json.loads((f/'checkpoint.json').read_text())
    require(cp['chain']==4663 and cp['end']==143753829 and cp['hash']=='0x2fab655362a7286b83909aed9b5c879b7534665fd392ba2beff52858c849f9b7')
    for k,h in cp['sha'].items():require(hashlib.sha256((f/k).read_bytes()).hexdigest()==h)
    orders={x['tx']:x for x in records(f,'transactions')}
    excluded={x['tx']for x in records(f,'excluded')}
    require(not excluded.intersection(orders))
    ledger={(x['tx'],x['log']):x for x in records(f,'ledger')}
    events=[]
    for z in records(f,'swaps'):
        h=z['tx'];q=orders.pop(h)
        require(all(z[k]==v for k,v in q.items())and q['url']==link(h))
        t=ledger[h,q['credit_log']]
        require(t['recipient']==q['recipient']and t['delta']==q['received_raw']and t['asset']==TOKEN[s])
        if s=='ARROWFARM':
            require(ledger[h,q['burn_log']]['recipient']==ZERO and ledger[h,q['burn_log']]['raw']==q['burn_raw'])
            note=f"执行器支出 {q['payment']} WETH，先换成 USDG。目标池交付 {q['received']} ARROWFARM，随后销毁 {q['burn']}。"
            if q['inventory_raw']!='0':note+='本次销毁包含份额赎回的旧库存，未多计买入。'
        else:
            note=f"收费钱包发起，池子付出 {z['amount']} PACKD。扣除两项费用后钱包实收 {q['received']}。后续转出单列。"
            if q['unallocated_raw']!='0':note+='交易附带的 ETH 多于入池量，差额去向待核。'
        events.append(dict(id=h,block=int(q['block']),time=q['utc'],kind='direct',url=link(h),label='直接买入 · '+s,note=note,legs=[leg(z,s)]))
    require(not orders and len(events)==cp['tx'])
    return events
def join(root,by):
    texts={
        'ARROWFARM':('Arrowfarm','所有者或指定执行人发起。执行人受支出上限约束，额度按秒恢复。金额由调用者指定，合约没有固定买入时刻。','113 笔均先用 WETH 换 USDG，再买 ARROWFARM。统计和散点只计目标池的 USDG → ARROWFARM。','买入后在同笔交易中销毁。12 笔还销毁了旧库存。另有 5 笔只销毁库存，已排除。','09-20 03:54 至 12-22 01:32 UTC。113 笔，末笔 12-04。升级后按交易复核，第二版源码未取得。',[('执行器',A),('目标池',V)]),
        'PACKD':('Packed','收费钱包自行发起，两个路由入口均换回 PACKD。未发现合约强制的买入时间或比例。','钱包支付 ETH，成交由共享合约与完整池 ID 共同定位。池端按毛额统计，扣费后的到账量见每笔明细。','钱包收币，另有 12 笔转入 dead，无法逐笔配对。剔除 3 笔撤流动性和 17 笔创建人转账。','09-10 18:30 至 12-22 01:32 UTC。16 笔，末笔 11-03。仅覆盖该收费钱包，部分 ETH 差额去向未核。',[('收费钱包',W),('共享合约',U),('扣费合约',HOOK)])}
    for s,(name,rule,path,dest,scope,actors)in texts.items():
        require(not by.get(s,{}).get('events'))
        f=root/RUN/s.lower();base='../'+RUN+s.lower()+'/'
        by[s]=dict(symbol=s,name=name,kind='direct',chain='Robinhood Chain',rule=rule,path=path,destination=dest,
             scope='2026 年 '+scope+'最近七天未见买入。未启用监控。',
             actors=[dict(label=k,address=a,url=addr(a))for k,a in actors+[(s,TOKEN[s])]],
             source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=evidence(f,s))
