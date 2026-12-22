"""Historic LINK automation. The current auction remains a separate linked series."""
from buyback_v031 import records,index
from decimal import Decimal as D,localcontext
import json,hashlib
RUN='research/buyback_paths/runs/20261221T201759Z-22/paths/link/'
AUTO='0x36e827ba2b270535ca1b099a6ba2b280ddc0315e'
FEE='0xd6e39d42acee7abcc460e6ea78a0844a0980e78f'
VAULT='0x5680681ed3767b96914ce741a308155c7fb9171d'
POOL='0xa6cc3c2531fdaa6ae1a3ca84c2855806728693e8'
BRIDGE='0x88e6a0c2ddd26feeb64f039a2c41296fcb3f5640'
def check(v):
    if not v:raise ValueError('LINK historic pool proof failed')
def evidence(folder):
    test=json.loads((folder/'checks.json').read_text())
    cp=json.loads((folder/'checkpoint.json').read_text())
    check(cp['full']==test['incremental']==test['repeat']==test['full'])
    check(cp['status']=='revoked' and test['verified']==test['buyer']==test['independent'] and test['rejected']==4)
    book,swaps,hops=[list(records(folder,i))for i in ('transactions','swaps','hops')]
    digest=hashlib.sha256(json.dumps([book,swaps,hops],sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
    check(digest==cp['full']['digest'])
    ts={t['tx']:t for t in book}
    steps={(x['tx'],x['index']):x for x in hops}
    trigger={x['tx']:x for x in records(folder,'triggers')}
    temporary={x['tx']:x for x in records(folder,'lp_confirmed') if x['single']=='True'}
    check(len(temporary)==394 and temporary.keys()<=ts.keys())
    prior={(x['tx'],x['log']):x for x in records(folder,'prior')}
    check(len(book)==len(swaps)==len(ts)==len(trigger) and len(steps)==len(prior)==len(hops)==2*len(book))
    events=[]
    with localcontext() as ctx:
        ctx.prec=90
        for r,l in index(folder):
            h=r['tx'];t=ts.pop(h);x,y=[steps.pop((h,k))for k in ['0','1']]
            check(all(r[k]==v for k,v in t.items()) and all(k=='order' or r[k]==v for k,v in y.items()))
            check(t['kind']=='direct' and t['entry']== '0x6593c7de001fc8542bb1703532ee1e5aa0d458fd')
            check((t['payer'],t['buyer'],t['receiver'])==(FEE,AUTO,VAULT) and int(t['block'])<cp['revoked'])
            check(t['hops']=='2' and t['legs']=='1' and (x['pool'],y['pool'])==(BRIDGE,POOL))
            check(x['paid_raw']==t['paid_order'] and x['amount_raw']==y['paid_raw'] and y['amount_raw']==t['got_raw'])
            check(t['credit']==y['received'] and t['event']==x['order']==y['order'] and trigger[h]['matches']=='True')
            check(int(t['allocation'])<int(x['log'])<int(y['received'])<int(y['log'])<int(t['event']))
            check((x['input'],x['output'],y['input'],y['output'])==('USDC','WETH','WETH','LINK'))
            for leg in (x,y):
                q=json.loads(leg['state'])
                check(prior.pop((h,leg['log']))['sqrt']==str(q['sqrt0']))
                check(D(leg['paid'])*10**int(leg['input_decimals'])==int(leg['paid_raw']) and D(leg['amount'])*10**18==int(leg['amount_raw']))
                a,b=[(D(v*v)/2**192 if q['first'] else D(2**192)/(v*v))*10**(18-int(leg['input_decimals'])) for v in (q['sqrt0'],q['sqrt1'])]
                check(b>a>0 and abs(a/D(leg['before'])-1)<D('1e-25') and abs(b/D(leg['after'])-1)<D('1e-25'))
                check(abs((b/a-1)*100-D(leg['move_pct']))<D('1e-20'))
            note=f"旧版自动兑换。费用合约 #{t['debit']} 付 {t['payment_amount']} USDC，中转池 #{x['log']} 换 WETH。储备合约 #{t['credit']} 收到 LINK。参考区块比成交早 {trigger[h]['delay_s']} 秒。"
            if h in temporary:
                a=temporary[h]
                check(a['pool']==POOL and a['swap']==r['log'] and a['block']==t['block'] and a['same_signer']=='True')
                check(int(a['add_log'])<int(r['log'])<int(a['remove_log']) and 0<int(a['liq'])<=int(a['active_end']))
                note+=f"同块加池 #{a['add_log']}、撤池 #{a['remove_log']}，临时头寸占成交结束时活跃流动性的 {100*D(a['liq'])/D(a['active_end']):.2f}%。"
            events.append(dict(time=t['utc'],block=int(t['block']),id=h,url=t['url'],kind='direct',label='自动兑换 · 已撤权',note=note,legs=[l]))
    check(not ts and not steps and not prior)
    return events
def join(root,by):
    p=by['LINK'];folder=root/RUN;base='../'+RUN
    check(p['kind']=='linked' and all(r['kind']=='linked'for r in p['events']))
    ev=evidence(folder)
    p['actors'].extend([dict(label='时间与流动性',url=base+'时间与流动性.md'),dict(label='收款去向',url=base+'去向.md')])
    p['actors'][:0]=[dict(label=label,address=a,url='https://etherscan.io/address/'+a+'#'+tag)for a,label,tag in [(AUTO,'旧执行器','code'),(FEE,'费用合约','code'),(BRIDGE,'中转池','events')]]
    p.update(kind='direct',events=p['events']+ev,
        rule='旧版按配置走固定两跳，2026 年 7 月 22 日撤权。新版拍卖设最低报价，第三方自己选池。切换下方归因可对照两段历史。',
        path='旧版用 USDC 换 WETH，再换 LINK。只统计最后一跳。新版由 CoW 求解器或竞价人交付，池端毛量与钱包到账分列。',
        destination='旧版 LINK 先进入中间储备。按收支顺序推算，买入量中至少 99.998% 曾转入战略储备。转发原有 LINK 不计为买入。',
        scope=f"旧版 2025-08-07 至 2026-07-16 直接买入 {len(ev):,} 笔，1 个 LINK 池。新版 "+p['scope'],
        changes=[m for m in json.loads((folder/'markers.json').read_text())if m['time']<'2026-07-22T16:40:59Z']+p['changes'],
        guide=base+'图解.md',source=base+'方法.md',chart=base+'scatter.html',pack=base+'README.md')
