"""Robinhood Chain. Only the fee-funded V6 inner buy, one series per launch token."""
from decimal import Decimal as D,localcontext
from pathlib import Path
from functools import lru_cache
import hashlib,json
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T034145Z-38/paths/basestonk/'
E='https://robinhoodchain.blockscout.com/'
M='0x8366a39cc670b4001a1121b8f6a443a643e40951'
HOOK='0xf42bc6ca0d082d3af51771392cec847a01a6e044'
DEAD='0x000000000000000000000000000000000000dead'
SETS={'RHSTONK': ('0x7a665a986c9873dfa704701d978cee175c5cbd3c22aeebcbc7c2d52821286abd', '0x153469a7aac54fa108f874905a76c245527cb222', '0x5fc5360d0400a0fd4f2af552add042d716f1d168', 'USDG', 6, '0xa4fe50b7fd439aa3750d40fc0a43f31ec7d8e61f4557b9fd6d9d25ef79785154', 200, 1000, 100),
      'BIT': ('0x9bfd0d73947c1e53000a38b023dab67920281308b294952f005acc68b6a3dd38', '0x38684b2749dd1d587afae79c9f2bcc3bf38a0222', '0x6330d8c3178a418788df01a47479c0ce7ccf450b', 'COIN', 18, '0x68833d4c8c30dadbf78d535e52fb1c9bbbefdff7492d453cdc68983d775db11a', 200, 500, 2),
      'BLACKSHEEP': ('0xdd77f89d88dc553e16c8dc68aace6bdecd049693a26e3612c17a3454eebd82bc', '0x3d5982bcfd07830612e2747c9471afe40967e222', '0xad25ac6c84d497db898fa1e8387bf6af3532a1c4', 'BABA', 18, '0xc8105cf375cbd4f6cfcc9765b9942e56c8abf479491f30fba1d476bfade7e2a3', 360, 700, 2),
      'RAINBOWHOOD': ('0x1f3bc11644c152528ef9c9a3a9ee622232f49397d4ccf096651d3767d14fd4ef', '0x09b769621f6842f1baae879d440b8e33001bc222', '0x0bd7d308f8e1639fab988df18a8011f41eacad73', 'WETH', 18, '0xf515d9d93aea8d77a38af09719cc2f56d4e401744073079b9b30b985b8ebaa86', 500, 1000, 1)}
def check(ok):
    if not ok:raise ValueError('unverified BaseStonk fee, target, settlement or pool')
def tx(h):return E+'tx/'+h
@lru_cache(maxsize=4)
def index(s):
    f=Path(__file__).resolve().parents[1]/RUN/s.lower()
    return {(z['tx'],z['log']):z for z in records(f,'swaps')}
def check_leg(e,l,s):
    check(s in SETS)
    z=index(s).get((e.get('id'),str(l.get('pos'))))
    check(z and e['kind']=='direct'and e['url']==z['url']==tx(e['id'])and e['time']==z['utc']and e['block']==int(z['block'])and l==leg(z,s))
def leg(z,s):
    pid,u,v,asset,d,start,bps,share,n=SETS[s]
    check(z['version']=='BS6-38-v1'and z['chain']=='4663'and z['kind']=='direct'and z['acquired_from']=='seller_quote_fee')
    check(z['payer']==HOOK and z['recipient']==DEAD and z['pool']==z['from_pool']==M and z['pool_id']==pid and z['pool_url']==tx(start)+'?tab=logs&poolId='+pid)
    check(z['output']==s and z['output_token']==u and z['input_token']==v and z['asset']==z['input']==asset and z['output_decimals']=='18'and int(z['input_decimals'])==d and z['fee_ppm']=='3000')
    positions=[int(z[k])for k in ['trigger_log','buy_log','dead_log','buyback_log','split_log','fee_log']]
    check(positions==sorted(set(positions)) and z['log']==z['buy_log'])
    g=int(z['trigger_quote_raw']);cut=g*min(bps//2,100)//10000;creator=g*bps//10000-cut
    paid=creator*share//10000;got=int(z['amount_raw'])
    check(bps==int(z['sell_bps'])and share==int(z['burn_bps']) and int(z['platform_raw'])==cut and int(z['creator_raw'])==creator)
    check(paid==int(z['paid_raw'])==int(z['spent_raw'])>0 and got==int(z['received_raw'])>0)
    check(creator==paid+int(z['auto_lp_raw'])+int(z['distributed_raw']))
    swaps=json.loads(z['other_swaps'])
    ix=[i for i,w in enumerate(swaps)if w['sender']==HOOK]
    check(len(ix)==1 and ix[0]>0 and len(swaps)==int(z['pool_swaps']))
    pre,post=swaps[ix[0]-1:ix[0]+1]
    check(pre['log']==positions[0]and post['log']==positions[1]and pre['quote_delta']==g and pre['token_delta']==-int(z['trigger_in_raw'])<0)
    check(post['token_delta']==got and post['quote_delta']==-paid and pre['sqrt']==int(z['sqrt0']) and post['sqrt']==int(z['sqrt1']))
    check(-sum(x['quote_delta']for x in swaps)==int(z['net_quote_in_raw']) and swaps[-1]['sqrt']==int(z['tx_sqrt1']))
    with localcontext()as c:
        c.prec=90
        check(D(z['paid'])*10**d==paid and D(z['amount'])*10**18==got and D(z['trigger_quote'])*10**d==g)
        a=D(z['sqrt0'])**2*10**(18-d)/2**192;b=D(z['sqrt1'])**2*10**(18-d)/2**192
        net=(D(z['tx_sqrt1'])**2/D(z['tx_sqrt0'])**2-1)*100
        check(b>a>0 and abs(D(z['before'])-a)<D('1e-54')and abs(D(z['after'])-b)<D('1e-54')and abs(D(z['move_pct'])-(b/a-1)*100)<D('1e-50')and abs(D(z['whole_impact'])-net)<D('1e-50'))
    return dict(pool=M,poolId=pid,poolUrl=z['pool_url'],pos=int(z['log']),input=asset,output=s,paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
def collect(f,s):
    pid,u,v,asset,d,start,bps,share,n=SETS[s]
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==4663 and cp['pool']==pid and cp['end']==143812788 and cp['rule']=='BS6-38-v1'and cp['counts']['unknown']==0)
    for k,h in cp['sha'].items():check(hashlib.sha256((f/k).read_bytes()).hexdigest()==h)
    orders={i['tx']:i for i in records(f,'transactions')}
    fees={i['tx']:i for i in records(f,'fees')if i['kind']=='amm_buy'}
    receipts={i['tx']:i for i in records(f,'confirmed')}
    credits={(i['tx'],i['log']):i for i in records(f,'credits')}
    events=[]
    for z in records(f,'swaps'):
        h=z['tx'];o=orders.pop(h);u0=fees.pop(h);r=receipts.pop(h);k=credits.pop((h,z['dead_log']))
        check(all(z[key]==value for key,value in o.items())and z['url']==tx(h))
        check(u0['log']==z['fee_log']and u0['swap_log']==z['log']and u0['transfer_log']==r['log']==z['dead_log']and u0['burnt_in_fee_currency']==z['paid_raw']and u0['fee_currency']==v)
        check(z['hash']==r['hash']==k['hash']==u0['hash']and r['raw']==k['raw']==z['received_raw']and r['recipient']==k['to']==DEAD and r['source']==k['sender']==M)
        note=f"卖单 #{z['trigger_log']} 从池中取出 {z['trigger_quote']} {asset}（税前）。#{z['log']} 用其中 {z['paid']} 回买，#{z['dead_log']} 转入死地址。回买这一步 {D(z['move_pct']):+.8g}%，整笔同池 {D(z['whole_impact']):+.8g}%。"
        events.append(dict(id=h,block=int(o['block']),time=o['utc'],kind='direct',url=tx(h),label='卖出税回买 · 同池',note=note,legs=[leg(z,s)]))
    check(not orders and not fees and not receipts and len(events)==n==cp['counts']['tx'] and len(credits)==cp['counts']['direct_tax'])
    return events
def join(root,by):
    for s,(pid,u,v,asset,d,start,bps,share,n)in SETS.items():
        check(not by.get(s,{}).get('events'))
        f=root/RUN/s.lower();base='../'+RUN+s.lower()+'/'
        stats=next(records(f,'pools'));events=collect(f,s)
        when=events[-1]['time'][:10]
        limit='12 月有两笔。'if s=='RHSTONK'else '历史活动，12 月未见新买入。'
        by[s]=dict(symbol=s,name=s+' · BaseStonk V6',kind='direct',chain='Robinhood Chain',
            rule=f'交易者卖出 {s}，池子按 {bps/100:g}% 计税。平台先分走税款中的一部分，余款的 {share/100:g}% 用于原池回买。无需等到固定时刻。',
            path=f'{asset} → {s}。四个发行币各自回买，平台币 BSTONK 不在其中。图中只画回买这一步。同笔含卖单，{stats["negative_whole"]}/{n} 笔结束时池价低于开始时。',
            destination=f'池管理器把买到的 {s} 划入 0x…dEaD。另有 {stats["direct_tax_transfers"]} 条管理器直接划税记录剔除。未将死地址余额当作回购量。',
            scope=f'建池 {stats["from_utc"][:10]} 至 2026-12-22 03:26 UTC，最近一笔 {when}。{limit}历史回放，未启用监控。',
            actors=[dict(label=k,address=a,url=E+'address/'+a)for k,a in [('收费与回买',HOOK),('池管理器',M),('发行币',u),('报价币',v),('接收地址',DEAD)]],
            source=base+'方法.md',guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',changes=list(records(f,'changes')),events=events)
