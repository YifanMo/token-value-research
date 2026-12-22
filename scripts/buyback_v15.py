"""Direct purchases by Sushi Operations and the original conversion contract."""
import json
from decimal import Decimal as D,localcontext
from buyback_v031 import records,index
RUN='research/buyback_paths/runs/20261221T180418Z-15/paths/sushi/'
SAFE='0x19b3eb3af5d93b77a5619b047de0eed7115a19e7'
BAR='0x8798249c2e607446efb7ad49ec89dd1865ff4272'
MAKER='0xe11fc0b43ab98eb91e9836129d1ee7c3bc95df50'
TOKEN='0x6b3595068778dd592e39a122f4f5a5cf09c90fe2'
LABELS={'safe':'运营多签买入','maker':'旧 SushiMaker 转换'}
def check(c,msg):
    if not c:raise ValueError('SUSHI '+msg)
def verify_price(r):
    state=json.loads(r['state'])
    u,v,in0=state['pre'],state['post'],state['in0']
    n=10**(18-int(r['input_decimals']))
    dx,dy=int(r['paid_raw']),int(r['amount_raw'])
    check(D(r['amount'])*10**18==dy and D(r['paid'])*10**int(r['input_decimals'])==dx,'quantities')
    if r['version']=='2':
        a,b=u if in0 else u[::-1]
        x,y=v if in0 else v[::-1]
        check(x-a==dx and b-y==dy and state['final']+1==int(r['log']) and dy<=997*dx*b//(1000*a+997*dx),'reserves')
        old,new=D(a)*n/b,D(x)*n/y
    elif r['version']=='3':
        old,new=[D(2**192)*n/D(w)**2 if in0 else D(w)**2*n/2**192 for w in [u,v]]
    else:raise ValueError('SUSHI unknown price')
    check(abs(old/D(r['before'])-1)<D('1e-24') and abs(new/D(r['after'])-1)<D('1e-24') and abs((new/old-1)*100-D(r['move_pct']))<D('1e-24'),'price')
def project(folder):
    proof=json.loads((folder/'checks.json').read_text())
    check(proof['full']==proof['incremental']==proof['repeated'] and proof['overlap']>0 and len(proof['negative'])>=73,'recheck')
    meta={v['pool']:v for f in ['pools','extra']for v in records(folder,f)}
    tx={v['tx']:v for v in records(folder,'transactions')}
    delivery={v['tx']:v for v in records(folder/'safe','delivery')}
    convert={(v['tx'],v['event']):v for v in records(folder/'maker','convert')}
    exempt={(v['tx'],v['log'])for v in records(folder/'maker','other')}
    parts={k:[] for k in tx}
    with localcontext() as ctx:
        ctx.prec=90
        for r,l in index(folder):
            h=r['tx'];o=tx[h];m=meta[r['pool']]
            check(all(r[k]==v for k,v in o.items()) and r['kind']=='direct' and r['chain']=='1','order')
            check(r['output_address']==TOKEN and r['input_address']==m['quote'] and r['input']==m['symbol'] and r['version']==m['version'] and not r['pool_id'],'assets')
            check((h,r['log'])not in exempt and max(int(r['pay_log']),int(r['receive_log']))<int(r['log']),'legs')
            verify_price(r)
            if r['method']=='maker':
                v=convert[h,r['origin_log']]
                check(r['payer']==MAKER and ((v['swap']==r['log'] and r['receiver']==BAR and v['pool']==r['pool']) or (v['via_log']==r['log'] and r['receiver']==MAKER and v['sent_logs']==r['redeem_log'])),'conversion')
            else:
                check(r['method']=='safe' and r['payer']==r['receiver']==r['executor'] and r['credit_log'] and int(r['pay_order'])<int(r['log'])<int(r['credit_log']),'route')
            parts[h].append(l)
        events=[]
        for h,o in tx.items():
            ls=parts[h];m=o['method'];bought=D(o['bought']);stock=D(o['stock_raw'])/10**18
            check(o['beneficiary']==BAR and len(ls)==int(o['legs']) and sum(D(l['amount'])for l in ls)==bought,'pool totals')
            if m=='safe':
                v=delivery[h]
                check(o['buyer']==SAFE and v['version2']=='True' and 0<int(v['delay'])<=86400 and abs(D(v['bar_got'])-D(v['safe_receive']))<D('.01'),'forward')
                check(v['sent'].endswith(o['forward_tx']+'#eventlog') and D(v['safe_receive'])==D(o['credit']) and D(v['direct'])==bought and bought+D(v['redeemed'])==D(v['retained'])+D(v['additional_paid'])+D(o['credit']),'safe accounting')
                note=f"多签付 {v['pay']} USDC，池内直接买到 {o['bought']} SUSHI。另赎回 {v['redeemed']}，实收 {v['safe_receive']}，{v['delay']} 秒后转给 SushiBar {v['bar_got']}。赎回和转交不计买入。"
            else:
                group=[v for (k,_),v in convert.items()if k==h]
                check(o['buyer']==MAKER and group and sum(int(v['bought_raw'])for v in group)==int(o['bought_raw']) and bought+stock==D(o['credit']),'old maker')
                note=f"旧合约执行 {len(group)} 次转换，池内购入 {o['bought']} SUSHI，交给 SushiBar。另有 LP 存量 {stock:f} 枚未计买入。"
                if any(l['move']>10 for l in ls):note+=' 同笔还有其他兑换，单腿涨幅不代表整笔变动。'
            events.append(dict(time=o['utc'],block=int(o['block']),id=h,url=o['url'],kind='direct',label=LABELS[m],note=note,legs=ls))
    summary=proof['full']['metrics']
    check(len(tx)==summary['tx'] and sum(map(len,parts.values()))==summary['legs'],'totals')
    base='../'+RUN
    return dict(symbol='SUSHI',name='Sushi',chain='Ethereum',kind='direct',
        rule='运营多签选择时点和路由。旧 SushiMaker 由外部账户触发，把持有的 LP 份额换回两种资产，再按合约配置兑换。两种方式均未规定每月执行日期。',
        path='多签付 USDC，经路由拆单，先收币后转交。旧合约兑换后直接或经自身转交。只计池内实际买到的 SUSHI，已扣除存量和 xSUSHI 赎回。',
        destination='两路最终均向 SushiBar 交币。多签实收与池端毛量有差额，详见图解。极小池与同笔其他操作会让单腿价格剧烈变化。',
        scope='2026-07-07 至 12-21 17:39 UTC，含旧合约 67 笔和运营多签 3 笔。8、9 月未核到这两路成交。其他执行人另查，未启用监控。',
        actors=[dict(label=n,address=a,url='https://etherscan.io/address/'+a+'#code')for n,a in [('运营多签',SAFE),('旧 SushiMaker',MAKER),('收款合约',BAR)]],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=json.loads((folder/'markers.json').read_text()),events=events,
        channels=[dict(name=v,guide=base+k+'/图解.md',chart=base+k+'/scatter.html')for k,v in LABELS.items()])
def join(root,by):
    check('SUSHI' not in by,'duplicate')
    by['SUSHI']=project(root/RUN)
