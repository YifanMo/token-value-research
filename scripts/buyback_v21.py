"""Chainlink auction evidence. Only linked AMM components are plotted."""
from buyback_v031 import records,index
from decimal import Decimal as D, localcontext
import json,hashlib
RUN='research/buyback_paths/runs/20261221T195046Z-21/paths/link/'
NEW='0x8f3b89e0a78d16eab1493cc8bbc6f6f33339bc70'
COW='0x9008d19f58aabd9ed0d60971565aa8510560ab41'
MANAGER='0x000000000004444c5dc75cb358380d2e3de08a90'
CHANNELS={'cow':'CoW 结算','bid':'竞价回调'}
def check(c):
    if not c:raise ValueError('LINK auction evidence mismatch')
def validate(s,pools):
    key=s['pool_id'] or s['pool']
    check((s['pool']==MANAGER)==bool(s['pool_id']))
    check(pools[key]==(s['pool'],s['input'],s['family']) and s['output']=='LINK' and s['direction']==s['input']+'→LINK')
    check(int(s['paid_raw'])==D(s['paid'])*10**int(s['input_decimals']) and int(s['amount_raw'])==D(s['amount'])*10**18)
    q=json.loads(s['state']);p=10**(18-int(s['input_decimals']))
    if s['family']=='V2':
        (u,v),(a,b)=q['pre'],q['post']
        check(u-a==int(s['amount_raw']) and b-v==int(s['paid_raw']) and q['sync']+1==int(s['log']))
        left,right=D(v)*p/u,D(b)*p/a
    else:
        left,right=[(D(z*z)/2**192 if q['first'] else D(2**192)/(z*z))*p for z in (q['sqrt0'],q['sqrt1'])]
    check(left>0 and right>left and abs(left/D(s['before'])-1)<D('1e-25') and abs(right/D(s['after'])-1)<D('1e-25'))
    check(abs((right/left-1)*100-D(s['move_pct']))<D('1e-20'))
    check(s['precheck'] in ('reserves','parent','prior_swap') and s['buyer']==NEW and s['kind']=='linked')
    transfers={str(i):(a,b,q0)for i,a,b,q0 in json.loads(s['transfers'])}
    check(transfers[s['received']]==(s['pool'],s['delivery'],int(s['amount_raw'])))
    check(transfers[s['credit']]==(s['peer'],NEW,int(s['link_raw'])))
    check(int(s['received'])<int(s['credit']) and int(s['debit'])<int(s['credit']))
    check((s['method']=='cow' and s['peer']==COW and s['order_id'][66:106]==NEW[2:]) or (s['method']=='bid' and s['callback']=='True' and s['delivery']==s['peer']))
def project(folder):
    checks=json.loads((folder/'checks.json').read_text())
    cp=json.loads((folder/'checkpoint.json').read_text())
    check(checks['full']==checks['repeat']==checks['incremental']==cp['full'] and checks['negative']>=238)
    book=list(records(folder,'attribution'));rows=list(records(folder,'swaps'))
    digest=hashlib.sha256(json.dumps([book,rows],sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    check(digest==checks['full']['digest'])
    orders={(r['tx'],r['event']):r for r in records(folder,'orders')}
    for t in book:check(all(t[k]==v for k,v in orders.pop((t['tx'],t['event'])).items()))
    check(not orders)
    ts={r['tx']:r for r in records(folder,'transactions')}
    check([r for r in book if r['kind']=='linked']==list(ts.values()))
    pools={(p['pool_id']or p['pool']):(p['pool'],p['quote'],p['family']) for p in records(folder,'pools')}
    check(len(pools)==cp['full']['unique_pools'])
    legs={h:[]for h in ts}
    with localcontext() as ctx:
        ctx.prec=90
        for r,l in index(folder):
            h=r['tx'];check(all(r[k]==v for k,v in ts[h].items()))
            validate(r,pools);legs[h].append(l)
        events=[]
        for h,t in ts.items():
            ls=legs[h];m=t['method']
            check(len(ls)==int(t['legs']) and sum(D(l['amount'])for l in ls)==D(t['pool_output']))
            check(int(t['all_receipts'])==int(t['link_raw'])+int(t['surplus'])==int(t['from_pools'])+int(t['unclassified']))
            note=f"开拍后 {t['delay']} 秒。订单 #{t['event']} 付 {t['usdc']} USDC，#{t['credit']} 实收 {t['link']} LINK。已核池输出 {t['pool_output']} LINK，其他来源及结算余量分开核对。"
            events.append(dict(time=t['utc'],block=int(t['block']),id=h,url=t['url'],kind='linked',label='第三方 · '+CHANNELS[m],note=note,legs=ls))
    base='../'+RUN
    return dict(symbol='LINK',name='Chainlink',chain='Ethereum',kind='linked',
        rule='费用合约拨付 USDC 后开启最长两小时的拍卖。LINK 最低报价随时间下调。求解器或竞价人选择流动性来源，协议未指定池子。',
        path='费用合约 → 拍卖 → CoW 结算或直接竞价 → 收到 LINK。图中只展示资金能追到具体池的部分。钱包统计包含其他来源，两个数字不能相加。',
        destination='拍卖所得与原币来款经过中间合约，再转入战略储备。原币转入和储备归集均排除。',
        scope='2026-07-20 至 12-21 19:34 UTC。22 场拍卖，512 笔买入交易中核到 117 笔关联成交，16 池共 202 腿。竞价回调样本仅 11 月 12 日，CoW 延续至 12 月 17 日。未启用监控。',
        actors=[dict(label=n,address=a,url='https://etherscan.io/address/'+a+'#code')for n,a in [('拍卖合约',NEW),('中间合约','0x5680681ed3767b96914ce741a308155c7fb9171d'),('战略储备','0x9a709b7b69ea42d5eeb1cebc48674c69e1569ec6')]],
        source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',events=events,
        changes=json.loads((folder/'markers.json').read_text()),channels=[dict(name=v,guide=base+k+'/图解.md',chart=base+k+'/scatter.html')for k,v in CHANNELS.items()])
def join(root,by):
    old=by['LINK']
    check(old['kind']=='transfer' and not old.get('events') and old['exampleId'].startswith('0x9e631707'))
    by['LINK']=project(root/RUN)
