"""Verified X28, third-party X28, and SHOGUN. Admission uses immutable transaction and log keys."""
import hashlib,json
from decimal import Decimal as D,localcontext
from functools import lru_cache
from pathlib import Path
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T122647Z-50/'
XP='0x99f60479da6a49d55eba34893958cdaacc710ee9'
SP='0x25850456e063e9106b3cd2346a665cd7e272ed9f'
SH='0xf53d4f2e79d66605ae7c2cadc0a40a1e7cbe973a'
XB='0xa3144e7fcced79ce6ff6e14ae9d8df229417a7a2'
S='0xfd4cb1294df23920e683e046963117cae6c807d9'
X='0x5c47902c8c80779cb99235e42c354e53f38c3b0d'
T='0xf19308f923582a6f7c465e5ce7a9dc1bec6665b1'
ZERO='0x'+'0'*40
E='https://etherscan.io/'
EXPECTED={'x28':('X28','direct',XP,T,X,XB,'buynBurn()'),'external':('X28','linked',XP,T,X,SH,'buyX28()'),'shogun':('SHOGUN','direct',SP,X,S,SH,'buynBurn()')}
DIGESTS={'X28': '001e0afa8d1fe65fb41336c96a77bdd9cd43a6beeb7807a489bd679a700c4917', 'SHOGUN': 'f0f56b1665dc62ed84dcaabf24c050040742e1e2a2bd4498ee24ac6ac76de579', 'x28': '022144caa045bb871e2829fc28af901c77840508b0c855cc295220e1e062a433', 'external': '33c1165ad04f846667c773d44d208681914a8ea6ffe1055dacde92b0b74f2369', 'shogun': 'ba0d40318300efd9b8b828ac05a712a4adcc6c793c7b403c24005bf934f3bb1e'}
def check(b):
    if not b:raise ValueError('X28 or SHOGUN attribution, settlement, proof, quantity or pool price mismatch')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
@lru_cache(maxsize=1)
def verified():
    return {(r['tx'],r['log']):r for s,k,*_ in EXPECTED.values()for r in records(Path(__file__).resolve().parents[1]/RUN/'paths'/s.lower()/k,'swaps')}
def leg(z):
    check(z['rule']=='eth50.1'and z['chain']=='1'and not z['flag']and z['route']in EXPECTED)
    s,kind,pool,payin,target,buyer,action=EXPECTED[z['route']]
    check(z['pool']==pool and not z['pool_id']and z['pool_url']==E+'address/'+pool and z['url']==E+'tx/'+z['tx']+'#eventlog')
    check(z['payer']==z['buyer']==z['recipient']==buyer and z['input_token']==payin and z['output_token']==target and z['kind']==kind and z['action']==action)
    check(z['input']==('X28'if s=='SHOGUN'else'TITANX')and z['output']==s and z['decimals_in']==z['decimals_out']=='18')
    check(z['entry']in (z['origin'],buyer)and z['pool_call'].startswith(z['entry_call']+'.'))
    def i(k):return int(z[k])
    qty,cost,bonus,cap,retired=(i(k)for k in ['amount_raw','paid_raw','reward_raw','cap_raw','supply_out_raw'])
    check(min(qty,cost,cap)>0 and qty>=i('minimum')and 0<i('repetitions')<=i('max_reps'))
    check(i('timestamp')>i('previous')+i('interval')and i('first_second')==i('previous')+i('interval')+1)
    check(cost+bonus==i('gross_raw')==min(i('available_raw'),cap*i('repetitions'))and i('gross_raw')*i('rate_ppm')//1000000==bonus)
    check(i('received_log')<i('log')<i('burn_log')<i('event_log')<i('reward_log'))
    check(i('delivered_raw')+i('inventory_raw')==retired and i('inventory_raw')>=0)
    with localcontext()as ctx:
        ctx.prec=85
        check(D(z['paid'])*10**18==cost and D(z['amount'])*10**18==qty)
        if s=='SHOGUN':
            check(z['protocol']=='Uniswap V2'and z['fee_ppm']=='3000'and z['sink']==SH)
            check(i('payment_log')<i('received_log')<i('sync_log')<i('log')and i('burn_log')<i('lp_log')<i('event_log'))
            a,b,c,d=(i(k)for k in ['v2pre0','v2pre1','v2post0','v2post1'])
            check(min(a,b,c,d)>0 and a+cost==c and b-qty==d and qty==cost*997*b//(1000*a+997*cost))
            check(i('lp_raw')==retired*8//100 and i('burn_raw')==retired-i('lp_raw')and i('reserve_raw')==retired*64//100)
            check(i('reported_raw')==qty*28//100 and i('delivered_raw')==qty)
            before,after=D(a)/b,D(c)/d
        else:
            check(z['protocol']=='Uniswap V3'and z['fee_ppm']=='10000'and z['sink']==XB)
            check(i('received_log')<i('payment_log')<i('log')and i('liquidity')>0)
            a,b=i('sqrt0'),i('sqrt1');check(b>a>0)
            before,after=D(a)**2/(1<<192),D(b)**2/(1<<192)
            check(retired==i('burn_raw'))
            if kind=='direct':
                check(i('delivered_raw')==qty==i('reported_raw')and i('lp_raw')==i('kept_raw')==0)
            else:
                check(i('log')<i('delivery_log')<i('burn_log')<i('lp_log')<i('genesis_log')<i('event_log'))
                check(i('delivered_raw')==qty*20//100==i('reported_raw')and i('lp_raw')==qty*22//100 and i('genesis_raw')==qty*5//100)
                check(qty==sum(i(f+'_raw')for f in ('delivered','lp','genesis','kept')))
        check(D(z['before'])==before and D(z['after'])==after and D(z['move_pct'])==(after/before-1)*100)
    return dict(pool=pool,poolId='',poolUrl=z['pool_url'],pos=i('log'),input=z['input'],output=s,paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
def check_leg(e,l,s):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(z and s==z['output']and z['kind']==e['kind']and e['block']==int(z['block'])and e['time']==z['utc']and e['url']==z['url']and l==leg(z))
def detail(z,ev):
    check(ev['sender']==z['origin']and ev['entry']==z['entry']and ev['buyer']==ev['payer']==ev['receiver']==z['buyer'])
    def movement(pos,source,dest,qty,sym):
        with localcontext()as ctx:
            ctx.prec=85
            check([int(z[pos+'_log']),source,dest,format(D(z[qty+'_raw'])/10**18,'f'),sym]in ev['transfers'])
    b=z['buyer'];s=z['output']
    movement('received',z['pool'],b,'amount',s)
    movement('payment',b,z['pool'],'paid',z['input'])
    movement('burn',z['sink'],ZERO,'burn',s)
    movement('reward',b,z['origin'],'reward',z['input'])
    if z['kind']=='linked':
        movement('delivery',SH,XB,'delivered',s)
        movement('genesis',SH,z['genesis'],'genesis',s)
    if z['lp_log']:movement('lp',SH,z['lp_address'],'lp',s)
def info(s):
    a='../'+RUN;path=a+'paths/'+s.lower()+'/'
    p=dict(symbol=s,chain='Ethereum',kind='direct',receiptFiles=True,
        guide=path+'direct/图解.md',chart=path+'direct/scatter.html',pack=a+'复算.md',source=a+'证据.md',
        scope='以太坊 2026-05-01 至 12-22 11:34:47 UTC。已从两池与买方账户双向核查。更早历史只查了部分状态。可手动更新，未启用监控。')
    if s=='X28':
        actors=[('X28 买方',XB),('SHOGUN 买方',SH),('X28 代币',X),('支付币',T),('X28 销毁账户',XB)]
        p.update(name='X28',rule='自有买方面向公众，间隔必须超过 900 秒，单次预算上限 28 亿 TITANX。SHOGUN 用独立的 300 秒时钟。两者都先留 0.5% 给调用者。',
            path='两条路径都在 Uniswap v3 的 TITANX / X28 1% 池成交。以买方合约、内部调用和支付方向区分。铸币、领取手续费及调用者换走奖励另计。',
            destination='直接买入后清空买方 X28。关联买入仅 20% 交给 X28 销毁账户，22% 到 LP 地址、5% 到创始地址，其余留在 SHOGUN 买方。图中按池的总输出。',
            researchPaths={'direct':['X28 买方',None,'X28 销毁账户','销毁'],'linked':['SHOGUN 买方',None,'SHOGUN 买方','X28 销毁账户']},
            channels=[dict(name='SHOGUN 关联',guide=path+'linked/图解.md',chart=path+'linked/scatter.html')])
    else:
        actors=[('SHOGUN 买方',SH),('SHOGUN 代币',S),('支付币',X),('收币账户',SH)]
        p.update(name='Shogun',rule='调用间隔必须超过 300 秒。按每天更新的预算累积，最多 12 档，再扣 0.5% 调用奖励。余额充足时也会长时间无人调用。',
            path='SHOGUN 买方支付 X28，经 Uniswap v2 的 X28 / SHOGUN 0.3% 池买入。此前用 TITANX 买 X28 的步骤在 X28 项目下单列。',
            destination='约 92% 转零地址，8% 给 LP 地址。其中相当于总量 64% 的额度计入后续拍卖储备。买方销毁计数只增约 28%。成交量、当下销毁和净供应变化各有口径。',
            researchPaths={'direct':['SHOGUN 买方',None,'收币账户','销毁与 LP 分配']})
    p['actors']=[dict(label=n,address=v,url=E+'address/'+v+'#code')for n,v in actors]
    return p
def join(root,by):
    seen=set()
    for s in ('X28','SHOGUN'):
        check(not by.get(s,{}).get('events'))
        root0=root/RUN/'paths'/s.lower();p=info(s);events=[];markers=[]
        path=root0/'verified-flows.json';check(sha(path)==DIGESTS[s])
        details=json.loads(path.read_text())
        for route,(target,kind,pool,*_)in EXPECTED.items():
            if target!=s:continue
            f=root0/kind
            check(sha(f/'checkpoint.json')==DIGESTS[route])
            cp=json.loads((f/'checkpoint.json').read_text())
            check(cp['chain']==1 and cp['pool']==pool and cp['kind']==kind and cp['end']==26685672 and cp['start']==24996368)
            for name,digest in cp['sha'].items():check(sha(f/name)==digest)
            txs={z['tx']:z for z in records(f,'transactions')}
            check(len(txs)==cp['trades']==cp['legs']==cp['points'])
            for z in records(f,'swaps'):
                h=z['tx'];t=txs.pop(h);ev=details.pop(h)
                check(h not in seen and t['logs']==z['log']and t['orders']==z['event_log']and t['legs']=='1')
                seen.add(h);detail(z,ev)
                check(z['kind']==kind and z['route']==route and all(z[k]==t[k]for k in ['kind','hash','block','url','utc','payer','entry','recipient','paid_raw','amount_raw','burn_log']))
                label,note={'shogun':('X28 买 SHOGUN','约 8% 到 LP，零地址收到其余。'),
                    'x28':('自有预算','支付 TITANX，销毁账户持币。'),
                    'external':('SHOGUN 关联买入','池输出中 20% 交付销毁账户。')}[route]
                note+='事件 #'+z['event_log']+'，付入 #'+z['payment_log']+'，到账 #'+z['received_log']+'，销毁 #'+z['burn_log']+'，奖励 #'+z['reward_log']+'。'
                if int(z['same_tx_extra']):
                    note+=' 同笔另有调用者卖回 X28。散点只画本次买入，整笔同池变化 '+format(D(z['tx_combined_pct']),'+.5f')+'%。'
                events.append(dict(id=h,time=z['utc'],block=int(z['block']),kind=kind,label=label,url=z['url'],note=note,legs=[leg(z)],verifiedFlow=ev))
            check(not txs)
            markers.extend(dict(**i,kind=kind)for i in records(f,'changes'))
        check(not details)
        by[s]=dict(**p,events=events,changes=markers)
