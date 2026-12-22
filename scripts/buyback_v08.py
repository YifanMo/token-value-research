"""Count only unbroken third-party INV purchases into the buyDBR auction."""
from decimal import Decimal
import json
from buyback_v031 import index,records
RUN='research/buyback_paths/runs/20261221T155920Z-08/paths/inv/'
AU='0x7cac7f6be1f74d00d874bbacb98b531fa889d613'
POOLS={'0x5ba61c0a8c4dcccc200cd0ccc40a5725a426d002':'DOLA','0x328dfd0139e26cb0fef7b0742b49b0fe4325f821':'WETH'}
METHODS={'prepaid':'先结算池交易','deferred':'先交 INV 再付池款'}
def project(folder):
    checks=json.loads((folder/'checks.json').read_text())
    if checks['full']!=checks['replayed'] or len(checks['counter_tests'])!=14:raise ValueError('INV checks')
    orders={(t['tx'],t['auction_log']):t for t in records(folder,'orders')}
    excluded={x['tx']for x in records(folder,'unmatched')}
    market={(x['tx'],x['log']):x for x in records(folder,'market')}
    events=[]
    for r,l in index(folder):
        h=r['tx']
        if r['chain']!='1' or h in excluded or r['kind']!='linked' or POOLS[l['pool']]!=l['input'] or l['output']!='INV':raise ValueError('INV exclusion')
        z=orders.pop((h,r['auction_log']));m=market.pop((h,r['log']))
        if any(r[k]!=z[k] for k in ('block_hash','block','amount_raw','dbr_raw','bidder')) or z['credit']!=r['delivery'] or z['to']!=r['dbr_receiver']:raise ValueError('INV order')
        if any(r[k]!=m[k]for k in ('amount_raw','paid_raw','pool','block')):raise ValueError('INV market')
        if int(r['quote_post'])-int(r['quote_pre'])!=int(m['paid_raw']) or int(r['target_pre'])-int(r['target_post'])!=int(m['amount_raw']):raise ValueError('INV reserves')
        if Decimal(l['amount'])*10**18!=int(m['amount_raw']) or Decimal(l['paid'])*10**18!=int(m['paid_raw']):raise ValueError('INV units')
        pos=lambda k:int(r[k])
        route=r['delivery_path'].split('>')
        if route[:2]!=[r['pool'],r['receiver']] or route[-2:]!=[z['bidder'],AU] or len(set(route))!=len(route):raise ValueError('INV delivery')
        if not pos('receipt')<pos('delivery')<pos('mint')<pos('auction_log') or not pos('pay')<pos('sync')==pos('log')-1:raise ValueError('INV order of events')
        name=r['method']
        if (name=='prepaid' and pos('log')>=pos('delivery')) or (name=='deferred' and pos('pay')<=pos('auction_log')):raise ValueError('INV ordering')
        note=f"竞拍人 {z['bidder']}。池付 INV #{r['receipt']}，交拍卖 #{r['delivery']}，获 {r['dbr']} DBR（铸币 #{r['mint']}）。报价币支付 #{r['pay']}。"
        events.append(dict(time=r['utc'],block=int(r['block']),id=h,url=r['url'],kind='linked',label='第三方 · '+METHODS[name],note=note,legs=[l]))
    if any(h not in excluded for h,i in orders) or len(events)!=checks['matched']:raise ValueError('INV coverage')
    base='../'+RUN
    return dict(symbol='INV',chain='Ethereum',name='Inverse Finance',kind='linked',
        rule='竞拍者交 INV 换取新铸造的 DBR。合约检查储备乘积，竞拍者自行选择 INV 来源。没有固定买入池或时刻。',
        path='SushiSwap 两个池之一 → 竞拍者或中间合约 → DBR 拍卖合约。部分交易先从池拿 INV，竞拍后再向池付款。',
        destination='拍卖合约收下 INV，治理可按配置提取。只计同笔第三方等量交付，未按协议直接支出或销毁统计。',
        scope=f"2026-11-01 至 12-21 14:40 UTC。在 {checks['receipts']} 笔交易的 {checks['orders']} 次竞拍中，{len(events)} 笔能全程匹配到指定的两个池。其他池、混合来源及多次竞拍未计入。未启用监控。",
        actors=[dict(label='DBR 拍卖',address=AU,url='https://etherscan.io/address/'+AU+'#code')],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=json.loads((folder/'markers.json').read_text()),events=events,
        channels=[dict(name=METHODS[k],guide=base+k+'/图解.md',chart=base+k+'/scatter.html')for k in METHODS])
def join(root,by):
    if 'INV' in by:raise ValueError('duplicate INV')
    by['INV']=project(root/RUN)
