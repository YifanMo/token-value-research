"""ETHFI orders and solver legs are admitted and counted separately."""
from decimal import Decimal as D,localcontext
import json
from buyback_v031 import records,index
RUN="research/buyback_paths/runs/20261221T173325Z-13/paths/ethfi/"
BUY="0xa7b1d3a045fe9566513f3ecc858469640c88be29"
SAFE="0x43f4ca92f7f378bcdcf1508b866b5b6c47d6408c"
V4="0x000000000004444c5dc75cb358380d2e3de08a90"
METRIC="0x4f061b8e26eb762ed593d76c7567d54f320b9781"
PAIRS={'0x06f00544c0bc62e6db10f46d370dfccdc23d8189': ('WETH', 18), '0x80fa4c1fd0fbb9a4f071999af69531dee1016644': ('USDT', 6), '0xdefdac77a9a767a2c4eed826e1aead2dace53e1c': ('WETH', 18), '0x553f5e94603f1fcdaa08eb22499d59e4a39e2f8d071c3c6946c27e5e38754ffc': ('ETH', 18), '0x7538d3111238148077980be904fcb7eb6efd7e729978be59c65f5fb1ae2fb309': ('USDT', 6), '0x526cc4c56982e84ce640c387c0a5454fc2030d30f7fc77a8bb64d71718edbdaa': ('ETH', 18), '0x4f061b8e26eb762ed593d76c7567d54f320b9781': ('USDC', 6)}
CHANNELS={"proxy":"代理按小时分单","safe":"Safe 定时分单","presign":"Safe 单笔预签"}
DUST="0xbcf7fd8fcfafe674b725f6c2dc08e3ff450ebef6"
PAIRS.update({'0xbcf7fd8fcfafe674b725f6c2dc08e3ff450ebef6': ('WETH', 18), '0x4d396ccc5b7bf3112f59c35ee4cf22ee44451e66': ('USDC', 6), '0x2e9eef85c2822c6ec9ee3d3e7da32873797c478de9815ca3021c4b21665b619d': ('ETH', 18), '0xdc7fce4bd99f38e199da4a12c2c029195aa80c29d86b3176b3c1c99e25278d5c': ('ETH', 18)})
def price(t):
    d=json.loads(t['state'])
    if t['pool']==DUST:
        u,v=d['pre']
        a,b=d['post']
        dx,dy=int(t['paid_raw']),int(t['amount_raw'])
        if a-u!=dx or v-b!=dy or int(t['log'])!=d['sync']+1 or dy!=dx*997*v//(u*1000+dx*997) or t['anomaly']!='dust_reserves':
            raise ValueError('ETHFI reserve proof')
        return D(u)/v,D(a)/b
    if t['pool']!=METRIC:
        return [D(2**192)*10**(18-int(t['input_decimals']))/D(d[k])**2 for k in ('sqrt0','sqrt1')]
    result=[]
    for j,(i,dist,pos,length,extra) in enumerate(d['bins']):
        ref=d['bid_ask_ref'][2]
        lo=ref*(1000000+dist)//1000000
        hi=ref*(1000000+dist+length)//1000000
        top=2**104-1
        n=(lo*(top-pos)+hi*pos)//top
        if n!=d['px64'][j] or (d['slot0'][j]>>24)&top!=pos:raise ValueError('ETHFI Metric bin')
        result.append(D(n)/2**64)
    return result
def project(folder):
    checks=json.loads((folder/'checks.json').read_text())
    if checks['full']!=checks['incremental'] or checks['repeated']!=checks['full'] or len(checks['tests'])!=45:raise ValueError('ETHFI replay')
    summary=checks['full']['summary']
    orders={o['tx']:o for o in records(folder,'orders')}
    ts={o['tx']:o for o in records(folder,'transactions')}
    rejected={o['tx']for o in records(folder,'unmatched')}
    if rejected&ts.keys() or rejected|ts.keys()!=orders.keys() or len(orders)!=summary['orders']:raise ValueError('ETHFI population')
    plans={(r['buyer'],r['ctx']):r for r in records(folder,'plans')}
    auth={o['order_uid']:o for o in records(folder,'presigns')}
    transfers={(o['tx'],o['log']):o for o in records(folder,'flows')}
    legs={h:[]for h in ts}
    with localcontext() as ctx:
        ctx.prec=85
        for r,l in index(folder):
            h=r['tx'];t=ts[h];p=r['pool_id']or r['pool']
            if any(t[k]!=r[k]for k in t if k not in ('v1','v1_legs','v2','v2_legs')):raise ValueError('ETHFI tx conflict')
            if (r['pool']==V4)!=bool(r['pool_id'])or PAIRS.get(p)!=(r['input'],int(r['input_decimals'])) or r['output']!='ETHFI':raise ValueError('ETHFI pool key')
            if int(r['paid_raw'])!=D(r['paid'])*10**int(r['input_decimals']) or int(r['amount_raw'])!=D(r['amount'])*10**18:raise ValueError('ETHFI delta')
            before,after=price(r)
            if abs(before/D(r['before'])-1)>D('1e-18') or abs(after/D(r['after'])-1)>D('1e-18') or abs((after/before-1)*100-D(r['move_pct']))>D('1e-14'):raise ValueError('ETHFI price')
            if not int(t['pay_order'])<int(r['received'])<int(t['credit']):raise ValueError('ETHFI flow order')
            legs[h].append(l)
        events=[]
        for h,t in ts.items():
            m=t['method'];b=t['buyer'];ls=legs[h]
            if orders[h]!=t or t['chain']!='1' or t['kind']!='linked' or b!=(BUY if m=='proxy'else SAFE):raise ValueError('ETHFI attribution')
            if m=='presign':
                if auth[t['order_uid']]['authorization']!=t['plan']or t['ctx']:raise ValueError('ETHFI preSignature')
                note='单笔预签，不能从授权哈希读出交易池。'
            else:
                a=plans[b,t['ctx']]
                if a['creation']!=t['plan'] or a['sell_raw']!=t['usdc_raw'] or not t['opens']<=t['utc']<=t['expires']:raise ValueError('ETHFI TWAP')
                note=f"第 {t['part']} / {t['n']} 份，窗口开启后 {t['delay_s']} 秒结算。"
            debit=transfers[h,t['pay_order']];credit=transfers[h,t['credit']]
            if (debit['sender'],debit['activity'],debit['amount_raw'])!=(b,'order_debit',t['usdc_raw'])or (credit['recipient'],credit['activity'],credit['amount_raw'])!=(b,'order_delivery',t['got_raw']):raise ValueError('ETHFI payment')
            if len(ls)!=int(t['legs'])or sum(D(l['amount'])for l in ls)!=D(t['gross'])or D(t['gross'])!=D(t['got'])+D(t['excess'])or D(t['excess'])<0:raise ValueError('ETHFI split')
            note+=f"全单付款 #{t['pay_order']} 为 {t['usdc']} USDC。池端共 {t['gross']} ETHFI，买方实收 #{t['credit']} 为 {t['got']} ETHFI。"
            if any(l['pool']==DUST for l in ls):
                note+=' 本笔含极小储备 V2 池。该腿报价剧变，只代表这个池。'
            events.append(dict(time=t['utc'],block=int(t['block']),id=h,url=t['url'],kind='linked',label='第三方 · '+CHANNELS[m],note=note,legs=ls))
    if len(events)!=summary['tx']or sum(len(e['legs']) for e in events)!=summary['legs']:raise ValueError('ETHFI ledger')
    base='../'+RUN
    return dict(symbol='ETHFI',name='ether.fi',chain='Ethereum',kind='linked',
        rule='代理由机器人启动，早期每轮 2 或 4 份，10 月 7 日起观察到每轮 24 份。Safe 可分时下单或单笔预签。定时单在链上公开执行窗口，实际成交取决于价格与求解器。',
        path='买方支付 USDC → CoW 求解器选池 → ETHFI 到原买方。参考价池仅用于代理校验。统计 11 池关联买入毛量。V2 极小池有 3 个异常点，建议按池筛选。',
        destination='代理经跨链桥补充 Optimism 返现合约。Safe 经其签名人转出，部分回到当地多签。桥接、返现均不计作销毁。',
        scope=f"2026-09-07 至 12-21 17:13 UTC。{summary['orders']} 笔结算中 {summary['tx']} 笔通过池级核验。代理末次结算在 12 月 11 日，Safe 近期有成交。未启用监控。",
        actors=[dict(label=n,address=a,url='https://etherscan.io/address/'+a+'#code')for n,a in [('买入代理',BUY),('多签买方',SAFE)]],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=json.loads((folder/'markers.json').read_text()),events=events,
        channels=[dict(name=v,guide=base+k+'/图解.md',chart=base+k+'/scatter.html')for k,v in CHANNELS.items()])
def join(root,by):
    if 'ETHFI'in by:raise ValueError('duplicate ETHFI')
    by['ETHFI']=project(root/RUN)
