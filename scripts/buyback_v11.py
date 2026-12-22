"""eUSD RSRTrader. Validate each auction once, then the bidder's gross AMM legs."""
from decimal import Decimal,localcontext
import json
from buyback_v031 import records,index
RUN='research/buyback_paths/runs/20261221T164700Z-11/paths/rsr/'
CURVE='0xdb6925ea42897ca786a045b252d95aa7370f44b4'
UNI='0x32d9259e6792b2150fd50395d971864647fa27b2'
TRADER='0xe04c26f68e0657d402fa95377aa7a2838d6cba6f'
STAKE='0x18ba6e33ceb80f077deb9260c9111e62f21ae7b8'
MODES={'callback':'回调竞价','prepaid':'先买后竞价'}
def project(folder):
    c=json.loads((folder/'checks.json').read_text())
    if c['full']!=c['replayed'] or len(c['tests'])!=22:raise ValueError('RSR checks')
    orders={(r['tx'],r['settled']):r for r in records(folder,'orders')}
    ts={r['tx']:r for r in records(folder,'transactions')}
    market={(r['tx'],r['log']):r for r in records(folder,'market')}
    negative={r['tx']for r in records(folder,'unmatched')}
    legs={h:[]for h in ts}
    with localcontext() as ctx:
        ctx.prec=85
        for r,l in index(folder):
            h=r['tx'];tx=ts[h];p=l['pool']
            if r['chain']!='1' or h in negative or r['kind']!='linked' or p not in (CURVE,UNI) or l['output']!='RSR':raise ValueError('RSR admission')
            if any(r[k]!=v for k,v in tx.items()):raise ValueError('RSR changed tx')
            m=market.pop((h,r['log']))
            if any(r[k]!=v for k,v in m.items()):raise ValueError('RSR market')
            if Decimal(l['amount'])*10**18!=int(r['amount_raw']) or Decimal(l['paid'])*10**18!=int(r['paid_raw']):raise ValueError('RSR quantities')
            if not max(int(r['pay']),int(r['received']))<int(r['log'])<int(r['bid_log']):raise ValueError('RSR order of events')
            d=json.loads(r['state'])
            if p==CURVE:
                i=d['quote_index'];l['poolInputs']=['ETH+','eUSD']
                if i not in (0,1) or l['input']!=l['poolInputs'][i] or d['post'][i]-d['pre'][i]!=int(r['paid_raw']) or d['pre'][2]-d['post'][2]!=int(r['amount_raw']):raise ValueError('Curve state')
                def price(k,j):
                    g=d[j];s=d[k]
                    return Decimal(g[1]*s[4])/(g[0]*s[3] if i else 10**36)
                old,new=price('pre','gp0'),price('post','gp1')
            else:
                if l['input']!='WETH':raise ValueError('V3 quote')
                old,new=(Decimal(d[k])**2/2**192 for k in ('sqrt0','sqrt1'))
            if abs(old/Decimal(l['before'])-1)>Decimal('1e-18') or abs(new/Decimal(l['after'])-1)>Decimal('1e-18') or abs((new/old-1)*100-Decimal(r['move_pct']))>Decimal('1e-14'):raise ValueError('RSR spot')
            legs[h].append(l)
        events=[]
        for h,t in ts.items():
            o=orders.pop((h,t['settled']));ls=legs[h];mode=t['method']
            if o['classification']!=mode or o['rsr']!=t['got'] or o['auction']!=t['auction'] or o['sold']!=t['sold_raw'] or o['credit']!=t['credit'] or t['seller']!=TRADER or t['stake_address']!=STAKE:raise ValueError('RSR delivery')
            if int(t['parts'])!=len(ls) or int(t['pools'])!=len({l['pool']for l in ls}) or sum(Decimal(l['amount'])for l in ls)!=Decimal(t['gross']) or not 0<Decimal(t['got'])<=Decimal(t['gross']):raise ValueError('RSR split')
            if not int(t['bid_log'])<int(t['credit'])<int(t['settled'])<int(t['stake_log']):raise ValueError('RSR settlement')
            if (mode=='callback')!=(int(t['sold_log'])<int(t['bid_log'])):raise ValueError('RSR callback')
            label='第三方 · '+MODES[mode]
            note=f"竞拍人 {t['bidder']}。开放后 {t['duration_s']} 秒成交。全交易 {len(ls)} 腿共买 {t['gross']} RSR，支付拍卖 #{t['bid_log']} 共 {t['got']} RSR。交易器到账 #{t['credit']}，质押合约 #{t['stake_log']} 收到 {t['staked']} RSR。"
            events.append(dict(time=t['utc'],block=int(t['block']),id=h,url=t['url'],kind='linked',label=label,note=note,legs=ls))
    if any(h not in negative for h,i in orders) or len(events)!=c['matched']:raise ValueError('RSR unaccounted')
    base='../'+RUN
    return dict(symbol='RSR',name='Reserve Rights',chain='Ethereum',kind='linked',
      rule='eUSD 收入交易器发起 30 分钟荷兰拍卖，合约规定每秒应交多少 RSR。竞拍人自行选池，也可使用库存。',
      path='竞拍者先换到 RSR 再出价，或在竞拍回调中买入。Curve 同一池可付 ETH+ 或 eUSD，Uniswap V3 付 WETH。各币金额分列。',
      destination='拍卖把 RSR 交给收入交易器，再分配至 eUSD 的 RSR 质押合约。统计为池端毛量，同笔多腿按哈希去重，实际交付见展开项。',
      scope=f"2026-10-26 至 12-21 14:40 UTC。仅 eUSD。{c['auctions']} 次结算中 {c['actual_orders']} 次非零，{len(events)} 笔符合两种规则。先买后竞价仅见 11 月，回调近期有执行。未启用监控。",
      actors=[dict(label=k,address=a,url='https://etherscan.io/address/'+a+'#code')for k,a in [('收入交易器',TRADER),('质押合约',STAKE)]],
      guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=json.loads((folder/'markers.json').read_text()),events=events,
      channels=[dict(name=MODES[k],guide=base+k+'/图解.md',chart=base+k+'/scatter.html')for k in MODES])
def join(root,by):
    if 'RSR'in by:raise ValueError('duplicate RSR')
    by['RSR']=project(root/RUN)
