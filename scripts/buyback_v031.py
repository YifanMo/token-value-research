"""Join the v0.3.1 offline evidence with the original per-transaction checks."""
import csv
import json
from decimal import Decimal

RUN='research/buyback_paths/runs/20261221T142010Z-04/paths/'
def records(folder,name):
    with (folder/(name+'.csv')).open(encoding='utf-8-sig') as f:yield from csv.DictReader(f)

def index(folder):
    for row in records(folder,'swaps'):
        h=row['tx']
        pos=row.get('log') or row['log_index']
        if pos.isdigit():pos=int(pos)
        if row.get('kind',row.get('attribution')) not in ('direct','linked'):raise ValueError(h)
        if not row['url'].startswith('https://etherscan.io/tx/'+h):raise ValueError('bad tx link')
        price=row.get('move_pct',row.get('move'))
        yield row,dict(pool=row['pool'],poolId=row['pool_id'],poolUrl=row['pool_url'],pos=pos,
            input=row.get('quote') or row.get('input'),output=row.get('token') or row.get('output'),
            paid=row['paid'],amount=row.get('amount') or row.get('cow'),
            before=row['before'] or None,after=row['after'] or None,move=float(price) if price else None)

def enrich(p,folder):
    # Preserve the independently reconstructed buyer and actual delivery checks.
    existing={e['id']:e for e in p['events']}
    previous={(e['id'],str(l['pos'])):l for e in existing.values() for l in e['legs']}
    lookup={h:[] for h in existing}
    for r,l in index(folder):
        h=r['tx'];key=h,str(l['pos'])
        if h not in existing or int(r['block'])!=existing[h]['block'] or r.get('kind',r.get('attribution'))!=existing[h]['kind']:
            raise ValueError('buyer/event mismatch '+h)
        old=previous.pop(key,None)
        if old:
            if (l['pool'],l['poolId'],l['input'],l['output'])!=(old['pool'],old['poolId'],old['input'],old['output']):raise ValueError('wrong pair '+h)
            if any(Decimal(l[k])!=Decimal(old[k]) for k in ('paid','amount')):raise ValueError('amount changed '+h)
            if old.get('move') is not None and abs(old['move']-l['move'])>1e-7:raise ValueError('price changed '+h)
        elif not (p['symbol']=='REZ' and r['pay_log'] and r['delivery_logs'] and r['sqrt_before'] and r['sqrt_after']):
            raise ValueError('unexpected pool leg '+h)
        lookup[h].append(l)
    if previous or not all(lookup.values()):raise ValueError('missing buyer or leg')
    for h,e in existing.items():e['legs']=sorted(lookup[h],key=lambda l:int(str(l['pos']).split()[-1]))
    if p['symbol']=='AAVE':p['scope']+=' 77 腿有价，另 90 条 Balancer 缺连续前态。'
    if p['symbol']=='UNI':p['scope']='2026 年 12 月 6–21 日共 62 次兑换回执，其中 1740–1767 另核调用树。逐块核 14 个池的 294 条成交前后状态，不计无法分配到池的转入。'
    if p['symbol']=='REZ':
        p.update(path='ETHFlow 下单 → CoW 结算。关联到 USDC、ezETH、WETH 计价的四个池。',
            scope='公告钱包 2025-10-08 至 2026-02-04 共 225 笔，其他付款方 2025-09-12 至 11-24 共 14 笔。四池共 252 腿，含另查出的 10 腿。只计池端毛量，不能全部分给一张订单。')
    if p['symbol']=='COW':
        p['scope']+=' 其中 662 条 Uniswap 成交可核前后价格，Balancer 137 条缺价。'
    return p

def mkr(folder):
    meta=json.loads((folder/'summary.json').read_text())
    if meta['bad'] or meta['unmatched']:raise ValueError('review MKR gaps before publishing local data')
    actors=[('执行合约','0x0c10ae443ccb4604435ba63da80ccc63311615bc'),('盈余账户','0xa950524441892a31ebddf91d3ceefa04bf454466'),('LP 接收方','0xbe8e3e3618f7474f8cb1d074a26affef007e98fb')]
    deposits={r['tx']:r for r in records(folder,'transactions')}
    events=[];changes=[]
    for r,l in index(folder):
        z=deposits.pop(r['tx'])
        if z['payer']!=actors[0][1] or z['gov']!=actors[2][1] or z['received_mkr_wei']!=z['returned_mkr_wei'] or z['swap']!=r['log'] or r['block_hash']!=z['block_hash']:raise ValueError('MKR funding')
        note=f"Kick #{z['kick']} · 另投 {Decimal(z['liquidity_dai_wei'])/10**18:f} DAI 和本笔全部 MKR 加池，Mint #{z['mint']}，LP 到治理账户。"
        if z['other_swaps']!='0':note+=' 排除同笔其余池成交。'
        events.append(dict(time=r['utc'],block=int(r['block']),id=r['tx'],kind='direct',label='盈余买入后加池',note=note,url=r['url'],legs=[l]))
    if deposits or len(events)!=meta['n']:raise ValueError('incomplete MKR')
    changes=[dict(time=c['utc'],label=f"配置 {c['bump_dai']} DAI · 最短 {c['hop_seconds']} 秒",url='https://etherscan.io/tx/'+c['tx']+'#eventlog') for c in records(folder,'parameters')]
    return dict(symbol='MKR',name='Maker · 旧版盈余回购',chain='Ethereum',kind='direct',
        rule='公开触发盈余检查。执行合约受授权、冷却和预言机报价限制。回购后，额外支出 DAI，与购得的 MKR 一起存回同池。',
        path='盈余账户 Vow → FlapperUniV2 → 固定 DAI / MKR 池 → 执行合约',
        destination='买入的 MKR 全部回到池内。治理代理收到 LP 份额。下表只计买入，不计后续加池支出。',
        scope=f"旧版历史路径。以太坊区块 {meta['first']['first']:,} 至 {meta['last']['end_exclusive']-1:,}。2024-09-17 已切换执行合约。与 SKY 分开，历史样本不代表仍在执行。",
        actors=[dict(label=n,address=a,url='https://etherscan.io/address/'+a+'#code') for n,a in actors],
        source='../'+RUN+'mkr/README.md',changes=changes,events=events)

def sky_extension(p,folder):
    checkpoint=json.loads((folder/'checkpoint.json').read_text())
    base={r['id']:r for r in p['events']}
    for r,l in index(folder):
        if r['tx'] in base:
            e=base.pop(r['tx'])
            old=e['legs'][0]
            if (old['pos'],old['paid'],old['amount'],old['move'])!=(l['pos'],l['paid'],l['amount'],l['move']):raise ValueError('SKY overlap')
        else:
            if not (checkpoint['base']<int(r['block'])<=checkpoint['new'] and l['pool']==p['events'][0]['legs'][0]['pool']):raise ValueError('SKY unverified')
            p['events'].append(dict(time=r['utc'],id=r['tx'],url=r['url'],block=int(r['block']),kind='direct',label='回购买入 · 增量核验',note=r['flags'],legs=[l]))
    if base or len(p['events'])!=checkpoint['rows']:raise ValueError('SKY missing tx')
    p['scope']=f"区块 20,663,735 至 {checkpoint['new']:,}，最终确认至 {checkpoint['utc'].replace('T',' ').replace('Z',' UTC')}。保留原表 21,324 笔，另核 {checkpoint['added']} 笔。按同笔付款、收款、Swap 与相邻 Sync 校验，末日不完整。"

def join(root,by):
    folder=root/RUN
    for k in ['REZ','FLUID','COW','UNI','AAVE']:enrich(by[k],folder/k.lower())
    by['MKR']=mkr(folder/'mkr')
    sky_extension(by['SKY'],folder/'sky')
    for s in ['REZ','FLUID','COW','MKR','SKY','RAY','PUMP','AAVE','JUP','UNI']:
        prefix='../'+RUN+s.lower()+'/'
        by[s].update(guide=prefix+'图解.md',chart=prefix+'scatter.html',pack=prefix+'README.md')
