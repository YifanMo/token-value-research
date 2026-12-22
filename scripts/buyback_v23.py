"""Growth Committee pre-signed CoW order. NEST test and treasury transfers stay out."""
from buyback_v031 import records,index
from decimal import Decimal as D,localcontext
import hashlib,json
RUN='research/buyback_paths/runs/20261221T205822Z-23/paths/ldo/'
SAFE='0xf6f0732c1e9971497342c295141566e6f1a31e96'
COW='0x9008d19f58aabd9ed0d60971565aa8510560ab41'
LDO='0x5a98fcbea516cf06857215779fd812ca3bef1b32'
ST='0xae7ab96520de3a18e5e111b5eaab095312d7fe84'
W='0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'
DAO='0x3e40d73eb977dc6a537af587d48316fee66e9c8c'
def check(x):
    if not x:raise ValueError('LDO settlement proof mismatch')
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    test=json.loads((f/'checks.json').read_text())
    check(cp['full']==test['full']==test['incremental']==test['repeat'])
    data=[list(records(f,i))for i in ('transactions','swaps','non_pool','transfer_proof','tranches','ledger')]
    check(hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()==test['input_sha'])
    (o,),swaps,quotes,trans,tranches,history=data
    check(o['kind']=='linked' and o['buyer']==o['payer']==o['receiver']==SAFE and o['settlement']==COW and o['order'][66:106]==SAFE[2:])
    check(o['rule']==cp['rule'] and int(o['pre_block'])<int(o['block'])<=cp['end'] and o['payment']=='stETH')
    check(int(o['sell_raw'])*int(o['buy_min'])<=int(o['buy_raw'])*int(o['sell_max']))
    check({i['tx'] for i in history if i['asset']=='LDO' and i['src']==COW and i['dst']==SAFE}=={o['tx']})
    check(len(tranches)==6 and all(i['tx']!=o['tx'] for i in tranches))
    transfers={r['log']:(r['token'],r['payer'],r['receiver'],int(r['amount_raw'])) for r in trans if r['tx']==o['tx']}
    check(transfers[o['debit']]==(ST,SAFE,COW,int(o['sell_raw'])) and transfers[o['credit']]==(LDO,COW,SAFE,int(o['buy_raw'])))
    check(len(quotes)==4 and all(transfers[q['received']]==(LDO,q['maker'],COW,int(q['amount_raw'])) for q in quotes))
    check(sum(int(q['amount_raw'])for q in quotes)==int(o['from_quotes']))
    legs=[]
    with localcontext() as ctx:
        ctx.prec=90
        for s,l in index(f):
            check(all(s[k]==v for k,v in o.items()) and not l['poolId'] and s['family']=='Uniswap V3')
            check([l['input'],l['output'],s['token_address'],s['quote_address']]==['WETH','LDO',LDO,W])
            check(transfers[s['received']]==(LDO,l['pool'],COW,int(s['amount_raw'])))
            check(transfers[s['pay']]==(W,COW,l['pool'],int(s['paid_raw'])))
            check(int(o['debit'])<int(s['received'])<int(s['pay'])<int(s['log'])<int(o['credit']))
            check(D(l['paid'])*10**18==int(s['paid_raw']) and D(l['amount'])*10**18==int(s['amount_raw']))
            b,a=[D(s['sqrt'+k])**2/2**192 for k in ['0','1']]
            check(b==D(l['before']) and a==D(l['after']) and D(s['move_pct'])==(a/b-1)*100)
            legs.append(l)
        check(len(legs)==len({l['pool']for l in legs})==cp['full']['legs']==2)
        check(sum(D(l['amount'])for l in legs)==D(o['pool_output'])==D(cp['full']['received']))
        check(int(o['from_pools'])+int(o['from_quotes'])==int(o['buy_raw'])+int(o['settlement_delta']))
    return o,legs
def join(root,by):
    old=by['LDO']
    check(old['kind']=='test' and not old['events'])
    o,legs=evidence(root/RUN)
    note=f"预签后 {o['notice']} 秒结算，#{o['debit']} 付约 100 stETH。两池输出 {o['pool_output']} LDO，另有四笔报价交付。#{o['credit']} 多签合计收到 {o['buy']} LDO。图表只计两池毛量。"
    base='../'+RUN
    changes=[dict(time=o['pre_utc'],url=o['pre_url'],label='增长委员会预签订单，未锁定池子')]+[dict(c,label='NEST · '+c['label'])for c in old['changes']]
    by['LDO']=dict(symbol='LDO',name='Lido',chain='Ethereum',kind='linked',
        rule='增长委员会按批次获得 stETH。多签在 4 月 22 日预签订单，求解器 24 秒后成交。预签没有指定交易池，也没有约定这 24 秒。',
        path='多签付 stETH → CoW 结算 → Curve 换 ETH → WETH 买入 LDO。两座 Uniswap V3 池以外，还有四笔报价交易，未计入池级统计。',
        destination='多签实收约 60.01 万 LDO，随后与其他来款一起转回国库。六次返还约 2,601 万枚，仅一笔结算可关联到池。',
        scope='2026-03-19 至 12-21 20:45 UTC。历史样本 1 笔 2 腿，无跨月正例，未启用监控。独立的 NEST 路径 116 次跳过拨款，手动报价测试另列。',
        actors=[dict(label=n,address=a,url='https://etherscan.io/address/'+a+'#code')for n,a in [('增长委员会',SAFE),('CoW 结算',COW),('国库',DAO)]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=changes,
        events=[dict(time=o['utc'],block=int(o['block']),id=o['tx'],url=o['url'],kind='linked',label='第三方 · CoW 拆单',note=note,legs=legs)])
