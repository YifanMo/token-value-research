"""Only pool outputs linked to the Pendle execution proxy, including exact in-tx unwraps."""
import json
from decimal import Decimal as D,localcontext
from buyback_v031 import records,index
RUN='research/buyback_paths/runs/20261221T193127Z-20/paths/pendle/'
PROXY='0x9e08c5499f953c6297a7755bcbced383b606896b'
TOKEN='0x808507121b80c02388fad14726482e061b8da827'
FW='0x953eefd5536989a4eee15c7481730410458b0835'
MGR='0x000000000004444c5dc75cb358380d2e3de08a90'
ROUTER='0x888888888889758f76e7103c6cbf23abbf58f946'
IM='0xba8beea6f99895a4bdbc890cd28a49755439d390'
BACK='0x57271840cc823155b79a1b5ff0ec2d7f0345ab52'
def check(ok):
    if not ok:raise ValueError('PENDLE receipt, state or allocation mismatch')
def price(s):
    v=json.loads(s['state'])
    if 'sync'in v:
        a,b=v['pre'];c,d=v['post']
        check(int(s['paid_raw'])==d-b and a-c==int(s['amount_raw']) and v['sync']+1==int(s['log']))
        if s['token_address']==FW:
            check(s['input']=='fwWETH' and v['weth']<v['mint']<v['wrapped']<v['sync']<v['burn']<v['underlying']==int(s['received']))
        return D(b)/a,D(d)/c
    if 'px64'in v:
        out=[]
        for i,(base,dist,offset,width,fee) in enumerate(v['bins']):
            ref=v['bid_ask_ref'][2];mask=2**104-1
            lo=ref*(10**6+dist)//10**6;hi=ref*(10**6+dist+width)//10**6
            q=(lo*(mask-offset)+hi*offset)//mask
            check(q==v['px64'][i] and (v['slot0'][i]>>24)&mask==offset)
            out.append(D(q)/2**64)
        return out
    if s['pool']==MGR:
        check(v['lp']+v['protocol']-v['lp']*v['protocol']//1000000==int(s['fee_ppm']))
    scale=10**(18-int(s['input_decimals']))
    return [(D(q*q)/2**192 if v.get('first',True)else D(2**192)/(q*q))*scale for q in (v['sqrt0'],v['sqrt1'])]
EARLY='0x0e3cd0614d3a08bb7fee3f02fa20933b021705b6'
def project(folder):
    rot=json.loads((folder/'rotation.json').read_text())
    check((rot['block'],rot['old'],rot['new'],rot['logs'])==(25973861,EARLY,BACK,0))
    extra={r['tx']for r in records(folder,'hops')if r['step']=='unrelated_pool_payment'}
    proof=json.loads((folder/'checks.json').read_text())
    check(proof['full']==proof['incremental']==proof['repeat'] and proof['overlap']>0 and len(proof['negative'])>=210)
    ts={r['tx']:r for r in records(folder,'transactions')}
    incoming={(t['tx'],t['log']):t for t in records(folder,'flows') if t['tag'] in ('credit','paid')}
    path={(t['tx'],t['log']):t for t in records(folder,'hops') if t['step']=='pool_or_unwrap'}
    pools={p['pool']:p['input']for p in records(folder,'pools')}
    check(len(pools)==15 and len(ts)==proof['full']['tx'] and len(path)==proof['full']['legs'])
    amounts={h:[]for h in ts}
    with localcontext() as ctx:
        ctx.prec=90
        for s,l in index(folder):
            h=s['tx'];t=ts[h]
            check(all(s[k]==v for k,v in t.items()))
            check(s['input']==pools[s['pool_id']or s['pool']] and s['output']=='PENDLE' and (s['pool']==MGR)==bool(s['pool_id']))
            check(s['token_address']==(FW if s['input']=='fwWETH' else TOKEN))
            check(int(s['debit'])<int(s['log'])<int(s['credit']) and int(s['debit'])<int(s['received'])<int(s['credit']))
            check(path.pop((h,s['received']))['raw']==s['amount_raw'])
            a,b=price(s)
            check(0<a<b and abs(a-D(s['before']))<D('1e-28') and abs(b-D(s['after']))<D('1e-28') and abs((b/a-1)*100-D(s['move_pct']))<D('1e-22'))
            check(int(s['paid_raw'])==D(s['paid'])*10**int(s['input_decimals']) and int(s['amount_raw'])==D(s['amount'])*10**18)
            amounts[h].append(l)
        events=[]
        for h,t in ts.items():
            check(t['chain']=='1' and t['kind']=='direct' and t['selector']=='0x8328af2f')
            check((t['initiator'],t['buyer'],t['implementation'],t['router'])==(EARLY if int(t['block'])<rot['block'] else BACK,PROXY,IM,ROUTER))
            debit=incoming.pop((h,t['debit']));credit=incoming.pop((h,t['credit']))
            check((debit['sender'],debit['receiver'],debit['raw'])==(PROXY,ROUTER,t['usdt_raw']) and (credit['receiver'],credit['sender'],credit['raw'])==(PROXY,ROUTER,t['got_raw']))
            check(int(t['usdt_raw'])==int(t['pre_usdt'])//int(t['left_hours']) and int(t['usdt_raw'])*10**18//int(t['got_raw'])==int(t['average'])<=int(t['cap']))
            ls=amounts[h];check(len(ls)==int(t['legs']) and sum(D(v['amount'])for v in ls)==D(t['gross'])==D(t['got'])+D(t['diverted']))
            check(D(t['got'])*10**18==int(t['got_raw']) and D(t['usdt'])*10**6==int(t['usdt_raw']))
            note=f"第 {t['period']} 期，含本小时还剩 {t['left_hours']} 个小时。代理支付 #{t['debit']} 共 {t['usdt']} USDT，到账 #{t['credit']} 共 {t['got']} PENDLE。"
            if int(t['diverted_raw']):note+=f"池端另有 {t['diverted']} PENDLE 转至其他收款方。"
            if any(l['input']=='fwWETH'for l in ls):note+=' fwWETH 池先换出 fwPENDLE，同笔按 1∶1 兑回 PENDLE。'
            if h in extra:note+=' 池另向独立地址支付的代币未计入回购。'
            if h.startswith('0xe9da70afa03d'):note+=' 本单只走 V4 PENDLE / USDT，未经过主要 WETH 池。'
            events.append(dict(time=t['utc'],block=int(t['block']),id=h,url=t['url'],kind='direct',label='协议代理按小时买入',note=note,legs=ls))
        check(not incoming and not path and sum(int(t['got_raw'])for t in ts.values())==proof['full']['got'])
    base='../'+RUN
    return dict(symbol='PENDLE',name='Pendle',chain='Ethereum',kind='direct',
        rule='指定执行者每个 UTC 小时最多成功一次。合约按 USDT 余额和剩余小时数计算预算，限制平均买价。管理方可改截止时间与价格上限。',
        path='代理支付 USDT，路由可拆单。15 个池按末腿计量，含同笔等额解包的 fwPENDLE。555 笔走过主池。9 月 24 日有一笔只用 V4 的 USDT 池。',
        destination='图表按池端毛量统计。68 笔另有收款方，代理净收 917,801.11 PENDLE。八次质押后等量 sPENDLE 转入分发合约，未追到最终领取。',
        scope='2026-09-01 至 12-21 18:49 UTC，556 笔、1,850 条成交。9 月 14 日换执行人，按前态核对。手动增量已验证，未开启监控。',
        actors=[dict(label=k,address=a,url='https://etherscan.io/address/'+a+'#code')for k,a in [('回购代理',PROXY),('执行实现',IM),('现行执行账户',BACK),('早期执行账户',EARLY)]],
        excluded=[dict(label='质押与分发',id=r['tx'],url=r['url'])for r in records(folder,'distribution')],
        changes=json.loads((folder/'markers.json').read_text()),events=events,guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md')
def join(root,by):
    p=project(root/RUN)
    new={e['id']:e for e in p['events']}
    old=by['PENDLE']['events']
    check(len(old)==250 and all(new.get(e['id'])==e for e in old))
    by['PENDLE']=p
