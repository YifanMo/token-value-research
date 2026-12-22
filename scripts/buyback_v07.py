"""MNDE only. Require buyer and independent token-account history to agree with each pool leg."""
from collections import defaultdict
from decimal import Decimal
import json
from buyback_v031 import records
RUN='research/buyback_paths/runs/20261221T153450Z-07/paths/mnde/'
WALLET='BBaQsiRo744NAYaqL3nKRfgeJayoqVicEQsEnLpfsJ6x'
ATA='2aTn8J7HF9pfqT7SgSw7PTNkTdYj3k5CFri5HBP2vjGn'
MINT='MNDEFzGvMt87ueuHvVU9VcTqsAP5b3fTGPsHuuPA5ey'
ROUTERS={'JUP6LkbZbjS1jKKwapdHNy74zcZ3tLUZoi5QNyVTaV4':'Jupiter','proVF4pMXVaYqmy4NjniPh4pqKNfMmsihgd4wdkCX3u':'proVF','DF1ow4tspfHX9JwWJsAb9epbkA8hmpSEAtxXy1V27QBH':'DFlow'}
def project(folder):
    read=lambda name:json.loads((folder/name).read_text())
    checks=read('checks.json')
    if checks['full']!=checks['replayed'] or checks['counter_tests']!=8:raise ValueError('MNDE replay')
    credits={x['tx']:x for x in records(folder,'account') if int(x['change'])>0}
    pools={x['pool']:x for x in records(folder,'pools')}
    grouped=defaultdict(list)
    for r in records(folder,'swaps'):
        p=r['pool'];h=r['tx']
        if r['chain']!='Solana' or r['kind']!='direct' or r['receiver']!=ATA or r['payer']!=WALLET or r['sender']!=WALLET:raise ValueError('MNDE origin')
        if r['output']!='MNDE' or r['output_mint']!=MINT or r['program']!=pools[p]['program'] or r['input']!=pools[p]['quote']:raise ValueError('MNDE direction')
        if int(r['amount_raw'])!=int(r['target_pre'])-int(r['target_post']) or int(r['paid_raw'])!=int(r['quote_post'])-int(r['quote_pre']):raise ValueError('MNDE custody')
        if r['output_decimals']!='9' or Decimal(r['amount'])*10**9!=int(r['amount_raw']) or Decimal(r['paid'])*10**int(r['input_decimals'])!=int(r['paid_raw']):raise ValueError('MNDE units')
        if any(not r[k] for k in ('vault_in','vault_out','pay','receive','log','blockhash')):raise ValueError('MNDE evidence')
        if bool(r['move_pct'])==r['program'].startswith('675kPX9'):raise ValueError('MNDE reserves')
        leg=dict(pool=p,poolId='',poolUrl=r['pool_url'],program=r['program'],vaults=[r['vault_in'],r['vault_out']],pos=r['log'],input=r['input'],output=r['output'],paid=r['paid'],amount=r['amount'],before=r['before'] or None,after=r['after'] or None,move=float(r['move_pct']) if r['move_pct'] else None)
        grouped[h].append((r,leg))
    events=[]
    for t in records(folder,'transactions'):
        h=t['tx'];g=grouped.pop(h);credit=credits.pop(h)
        if any(any(t[k]!=r[k] for k in ('router','block','blockhash','url','sender','payer','receiver','utc','kind','deliver')) for r,l in g):raise ValueError('MNDE identity')
        if t['block']!=credit['slot'] or t['blockhash']!=credit['blockhash'] or len(g)!=int(t['legs']) or sum(int(r['amount_raw'])for r,l in g)!=int(t['received_raw']) or t['received_raw']!=credit['change']:raise ValueError('MNDE credit')
        if t['url']!='https://solscan.io/tx/'+h or t['kind']!='direct':raise ValueError('MNDE tx')
        note=f"钱包实际付 {t['sol']} SOL，收到 {t['received']} MNDE。主指令 {t['top']}，入账 {t['deliver']}。明细列终端池输入，中间兑换不重复计。"
        events.append(dict(time=t['utc'],id=h,block=int(t['block']),url=t['url'],kind='direct',label='直接买入 · '+ROUTERS[t['router']],note=note,legs=[l for r,l in g]))
    if credits or grouped or len(events)!=checks['full']['tx'] or sum(len(e['legs']) for e in events)!=checks['full']['legs']:raise ValueError('MNDE coverage')
    base='../'+RUN
    changes=[]
    for date,label in [('2026-09-13T02:00','样本仅此一笔 DFlow'),('2026-10-08T02:00','本段最后一笔 Meteora 成交'),('2026-10-25T03:00','观察到执行时段后移约一小时，原因待核')]:
        e=next(e for e in events if e['time'].startswith(date))
        changes.append(dict(time=e['time'],url=e['url'],label=label))
    return dict(symbol='MNDE',chain='Solana',name='Marinade',kind='direct',
        rule='MIP-22 将协议收入的 10% 用于回购。官方钱包签名，每次的时间、金额和选池没有查到链上强制安排。',
        path='钱包付 SOL → Jupiter、DFlow 或 proVF 路由 → 五个池中的一个或多个 → 同钱包的 MNDE 账户。仅统计最终换入 MNDE 的成交。',
        destination='买回的 MNDE 汇入专用账户。官方用途是按季发放给符合条件的质押者。账户转出单列，不计卖出或销毁。',
        scope='2026-09-01 至 12-21 03:01 UTC。独立核对 144 笔入账、319 条成交，其中 115 笔拆单。Raydium 的 26 条缺少当时有效储备。DFlow 仅 9 月见过一次。未启用监控。',
        actors=[dict(label=k,address=a,url='https://solscan.io/account/'+a) for k,a in [('签名付款钱包',WALLET),('MNDE 收款账户',ATA)]],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=changes,events=events,
        channels=[dict(name=k,guide=base+k.lower()+'/图解.md',chart=base+k.lower()+'/scatter.html') for k in ROUTERS.values()])
def join(root,by):
    if 'MNDE' in by:raise ValueError('duplicate MNDE')
    by['MNDE']=project(root/RUN)
