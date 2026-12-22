"""Proof-bound PSTR order import. No synthetic revenue, tax-sale legs or burns as extra buys."""
import hashlib,json
from decimal import Decimal as D,localcontext
from pathlib import Path
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T025339Z-36/paths/pstr/'
B='0xecc3ffee7f31ac5bfae85ff27fe5ce1df2de2463'
A='0xf01e7b40b9da303a0a097b69cd81c06c2c06b658'
T='0xb9cd945141f7d99fd562a6222accde5043350ad4'
W='0x'+'5'*40
ROUTER='0xb4a9c4e6ea8e2191d2fa5b380452a634fb21240a'
D0='0x'+'0'*40
K='0x67249a0e25286a23410be1128e9c2353bd78d5e2'
OWNER='0xdc011e1b7484cf0b5f5b0f44c215e89b4f894c58'
EX='https://hyperevmscan.io/'
def check(test):
    if not test:raise ValueError('invalid PSTR pool, payment, transfer, burn or attribution')
def leg(z):
    check(z['chain']=='999'and z['kind']=='direct'and z['payer']==B==z['entry']==z['recipient'] and z['destination']==D0)
    check(z['initiator']==K and z['selector']=='0xfe0d94c1' and z['router']==ROUTER and z['pool']==A and not z['pool_id'])
    check(z['pool_url']==EX+'address/'+A and z['url']==EX+'tx/'+z['tx'] and z['output_token']==T and z['input_token']==W)
    check(z['input']=='WHYPE'and z['output']=='PSTR'and z['fee_ppm']=='3000' and z['tax_bps']=='1000')
    order=[int(z[k])for k in ['payment_log','fee_log','tax_log','receipt_log','sync','log','burn_log','event_log']]
    check(order==sorted(set(order)) and order[5]==order[4]+1)
    check((int(z['previous_block']),int(z['previous_log']))<(int(z['block']),int(z['sync'])))
    u,v,r,s=[int(z[k])for k in ['r0','r1','s0','s1']]
    cost=int(z['payment_raw']);amt=int(z['amount_raw']);net=int(z['received_raw'])
    check(cost==r-u==int(z['paid_raw'])==int(z['cash_before'])-int(z['cash_after'])==min(50*10**18,u*2//100,int(z['cash_before']))>0)
    check(amt==v-s==cost*997*v//(1000*u+cost*997)>0 and net==amt-amt//10==int(z['stock_peak'])-int(z['stock_before'])>0)
    check(int(z['stock_before'])==int(z['stock_after']) and net>=int(z['min_out']) and int(z['tax_raw'])==amt//10)
    with localcontext()as ctx:
        ctx.prec=90
        check(D(z['amount'])*10**18==amt and D(z['paid'])*10**18==cost and D(z['received'])*10**18==net)
        p=D(u)/v;q=D(r)/s
        check(abs(p-D(z['before']))<D('1e-54')and abs(q-D(z['after']))<D('1e-54') and abs((q/p-1)*100-D(z['move_pct']))<D('1e-54'))
    return dict(pool=A,poolId='',poolUrl=z['pool_url'],pos=int(z['log']),input='WHYPE',output='PSTR',paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def check_leg(e,l,symbol):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(z and symbol=='PSTR'and e.get('kind')=='direct'and e.get('time')==z['utc'] and e.get('block')==int(z['block']) and e.get('url')==z['url'] and l==leg(z))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==999 and cp['start']==47932372 and cp['end']==54545053)
    for k,h in cp['sha'].items():check(hashlib.sha256((f/k).read_bytes()).hexdigest()==h)
    orders={i['tx']:i for i in records(f,'transactions')}
    tax={i['buy']:i for i in records(f,'tax_sales')}
    incoming={i['tx']for i in records(f,'deposits')}
    regs={i['tx']:i for i in records(f,'registrations')}
    events=[]
    for z in records(f,'swaps'):
        h=z['tx'];o=orders.pop(h);t=tax.pop(h)
        check(all(z[k]==v for k,v in o.items())and not h in incoming and not h in regs and t['tx']!=h)
        check(t['tax_raw']==o['tax_raw']and int(t['clear']) and all(x in incoming for x in regs[o['sync_tx']]['upstream'].split('|')))
        note='池端毛额扣 '+o['tax']+' PSTR 税后，实际到账并同笔销毁 '+o['received']+' PSTR。支付日志 '+o['payment_log']+'，到账 '+o['receipt_log']+'，销毁 '+o['burn_log']+'。'
        if o['flag']:note+=' 旧库存未计入。'
        if o['bound']=='reserve':note+=' 本次触及 WHYPE 储备的 2% 上限。'
        if o['bound']=='per_call':note+=' 本次触及 50 WHYPE 上限。'
        events.append(dict(id=h,block=int(z['block']),time=z['utc'],kind='direct',url=z['url'],label='直接买入 · 同笔销毁',note=note,legs=[leg(z)]))
    check(not orders and not tax and len(events)==cp['tx']==793)
    return events
def join(root,by):
    check(not by.get('PSTR',{}).get('events'))
    f=root/RUN;base='../'+RUN
    by['PSTR']=dict(symbol='PSTR',name='PaperStrategy',kind='direct',chain='HyperEVM',
        rule='执行器登记 WHYPE 收入后分 10% 给团队。买入至少相隔 60 秒，单笔最多为可用余额、50 WHYPE 和池内 WHYPE 储备的 2% 三者中的最小值。需要有人触发。',
        path='上游先将 USDC 换成 WHYPE。两套转换合约与上游池先后出现。回购始终经同一 HyperSwap 池买入 PSTR。这里仅统计最后的目标币买入。',
        destination='图表用池端毛额。每笔扣除 10% 交易税，合约收到的净额同笔销毁。税款后续另行卖出，可能混有其他税款，未并入买入统计。',
        scope='2026-10-07 20:00 至 12-22 02:55 UTC。1 池 793 笔，末笔在 12 月 16 日。近期是否延续待核。执行器依据运行码分析，未启用监控。',
        actors=[dict(label=k,address=a,url=EX+'address/'+a)for k,a in [('执行合约',B),('团队多签',OWNER),('路由',ROUTER),('PSTR',T),('池子',A)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=evidence(f))
