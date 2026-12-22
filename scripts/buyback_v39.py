"""Two Ethereum buy-and-burn contracts. Require the final verified pool, exact payee, amounts, and burn."""
import hashlib,json
from pathlib import Path
from decimal import Decimal as D, localcontext
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T071535Z-39/paths/'
E='https://etherscan.io/'
ITEMS={
    'INFX':('InfernoX','INF','0x4e4e53937985a5ce7d0935cf914106ca3b304726','0x6f6ff23cf120bdd3ea29f1bdf240bbdaed9f7bb7','0xfeb48b600fb9bb991b2fa27ff30e783d88593ebd','0x00f116ac0c304c570daaa68fa6c30a86a04b5c5f'),
    'HYDRA':('Hydra','DRAGONX','0xfef10de0823f58df4f5f24856ab4274ededa6a5c','0xf8f0ef9f6a12336a1e035adddbd634f3b0962f54','0xcc7ed2ab6c3396ddbc4316d2d7c1b59ff9d2091f','0x96a5399d07896f757bd4c6ef56461f58db951862')
}
def check(ok):
    if not ok:raise ValueError('Buy-and-burn order, pool, payer, envelope or amount mismatch')
@lru_cache(maxsize=2)
def verified(s):
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN/s.lower(),'swaps')}
def leg(r,s):
    name,pay,b,p,t,u=ITEMS[s]
    check(r['v']=='v3-direct-39.1'and r['symbol']==s and r['chain']=='1'and r['kind']=='direct'and not r['flag'])
    check(r['url']==E+'tx/'+r['tx']+'#eventlog' and r['pool']==p and r['pool_url']==E+'address/'+p and not r['pool_id'])
    check(r['entry']==r['approved']==r['payer']==r['recipient']==b and r['selector']=='0xc179306c')
    if r['envelope']=='direct':
        check(r['outer']==b and r['outer_sig']==r['selector'])
    else:
        check(s=='INFX'and r['envelope']=='delegated'and r['outer']=='0xdb9b1e94b5b69df7e401ddbede43491141047db3' and r['outer_sig']=='0xcef6d209')
    check(r['input']==pay and r['asset']==r['input_token']==u and r['output']==s and r['token']==r['output_token']==t)
    check(r['protocol']=='Uniswap V3'and r['fee_ppm']=='10000'and r['input_decimals']==r['output_decimals']=='18')
    logs=[int(r[i+'_log'])for i in ('received','pay','swap','burn','event','reward')]
    check(logs==sorted(set(logs))and r['log']==r['swap_log'])
    q,amt,rew=map(int,[r['paid_raw'],r['amount_raw'],r['reward_raw']])
    check(q==int(r['payment_raw'])>0 and amt==int(r['output_raw'])==int(r['burn_raw'])>0)
    check(int(r['unix'])>int(r['prev_buy'])+int(r['cooldown']))
    check(rew+q==int(r['gross_raw'])==min(int(r['cash_raw']),int(r['cap_raw']))and rew==(q+rew)*int(r['incentive_ppm'])//10**6)
    with localcontext() as c:
        c.prec=80
        check(D(r['paid'])*10**18==q and D(r['amount'])*10**18==amt)
        a,b1=D(r['sqrt0']),D(r['sqrt1'])
        check(a>b1>0 and D(r['before'])==D(2**192)/a**2 and D(r['after'])==D(2**192)/b1**2)
        check(D(r['move_pct'])==((a/b1)**2-1)*100)
    return dict(pool=p,poolUrl=r['pool_url'],pos=int(r['log']),input=pay,output=s,paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    check(s in ITEMS)
    r=verified(s).get((e.get('id'),str(l.get('pos'))))
    check(r and e['kind']=='direct' and e['block']==int(r['block'])and e['time']==r['utc'] and e['url']==r['url'] and l==leg(r,s))
def evidence(f,s):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['start']==24996368 and cp['rule']=='v3-direct-39.1')
    for name,hx in cp['sha'].items():check(hashlib.sha256((f/name).read_bytes()).hexdigest()==hx)
    txs,terms,prices=({r['tx']:r for r in records(f,k)}for k in ('transactions','terms','minimum'))
    edges=list(records(f,'edges'))
    check(int(edges[-1]['block'])==cp['end'] and edges[-1]['hash']==cp['hash'])
    check(int(edges[0]['block'])+1==cp['start'])
    matched={i['tx']:i for i in records(f,'market')if i['assigned']=='True'}
    check(all(i['inclusion']=='excluded' and i['tx']not in txs for i in records(f,'excluded')))
    out=[];paid=got=0
    for z in records(f,'swaps'):
        h=z['tx'];t=txs.pop(h);q=terms.pop(h);m=matched.pop(h);w=prices.pop(h)
        check(all(z[k]==v for k,v in t.items()))
        check(m['hash']==z['hash'] and m['pool']==z['pool']==q['pool'] and m['sender']==m['recipient']==z['payer'])
        check(q['entry']==z['outer']and q['origin']==z['initiator']and q['approved']==z['payer'] and int(q['inventory'])==0)
        check(q['log']==z['log']==m['log']and q['expected']==m['quote']==z['paid_raw'] and m['sqrt']==z['sqrt1'] and q['reward']==z['reward_raw'])
        check(-int(m['target'])==int(z['amount_raw'])==int(w['got_raw'])>=int(w['min_raw'])>0)
        check(w['basis']==('pool_observe' if s=='INFX' else 'spot'))
        paid+=int(z['paid_raw']);got+=int(z['amount_raw'])
        via='委托账户内部调用'if z['envelope']=='delegated'else'直接调用'
        note=f"{via} buynBurn。到账 #{z['received_log']}，付款 #{z['pay_log']}，销毁 #{z['burn_log']}，回购事件 #{z['event_log']}。执行奖励 #{z['reward_log']} 单列。"
        out.append(dict(id=h,time=z['utc'],block=int(z['block']),url=z['url'],label='合约回购并销毁',kind='direct',legs=[leg(z,s)],note=note))
    check(not txs and not terms and not matched and not prices and len(out)==cp['counts']['tx'])
    for k,total in [('total_paid',paid),('swap_burn',got)]:check(int(edges[-1][k])-int(edges[0][k])==total)
    return cp,out
def join(root,by):
    for s,(name,pay,b,p,t,u)in ITEMS.items():
        check(not by.get(s,{}).get('events'))
        path=RUN+s.lower()+'/'
        a='../'+path
        f=root/path
        cp,events=evidence(f,s)
        inf=s=='INFX'
        rule=('上次执行后须严格超过冷却时间。5 月 9 日开始实际回购，9 月 9 日冷却从 12 小时缩至 3,200 秒，单笔上限最终调至 4 亿 INF。允许执行后，仍要有人调用。'if inf else '上次执行后须严格超过 1,800 秒。有人调用才会买，本段单次上限 800 万 DRAGONX。执行奖励按代码中的 TitanX 参数计算。')
        pathtext=('INF 换 INFX。最低收币量参考 300 秒均价。' if inf else 'DRAGONX 换 HYDRA。最低收币量参考即时池价。另买 DRAGONX 的交易未计入。')
        rule2=('领费销毁另计。12 月还观察到铸币者同笔卖出，供应量有增加。'if inf else '只统计该池收到后销毁的 HYDRA，其他币种的销毁不计入。')
        scope='2026-05-01 至 '+cp['through'][:19].replace('T',' ')+' UTC。仅限链上登记的付款方和该池，已核 '+format(len(events),',')+' 笔。'+('6 至 8 月和 10 月无买入，11 月仅 1 笔。' if inf else '')+'可手动更新，未启用监控。'
        by[s]=dict(symbol=s,name=name,chain='Ethereum',kind='direct',rule=rule,path=pathtext+' Uniswap V3 费率 1%。图中金额已扣除执行奖励。',destination='成交后代币回到付款合约，同笔销毁。'+rule2,scope=scope,
            actors=[dict(label=n,address=v,url=E+'address/'+v+'#code')for n,v in [('付款与销毁',b),('目标代币',t),('支付资产',u)]],
            source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=events)
