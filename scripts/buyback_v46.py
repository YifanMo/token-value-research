"""BuilDeFi buy-and-burn modules. Only the final AMM leg enters charts, after validating the separate funding and delivery ledgers."""
import hashlib,json
from pathlib import Path
from functools import lru_cache
from decimal import Decimal as D,localcontext
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T103742Z-46/paths/'
P='0x000000000004444c5dc75cb358380d2e3de08a90'
ZERO='0x'+'0'*40
ROUTE='0xcaced41f1d1deb1c6c87e4499b96500ca9664621'
CORE='0x2ce9a5679e9fd04ba111a1f92236d739ffc4d124'
E='https://etherscan.io/'
PROJECTS={'BILLD': {'proxy': '0x38e1142746b8ba332979daf988055a0ddd90e42a', 'implementation': '0x75ef8a999ec8cbfc1f9529fe5af1b4c697633568', 'hook': '0x803d9db0f5dc76591663c1991fe4f0ba4156bacc', 'quote': '0x0000000000000000000000000000000000000000', 'token': '0x9dee4ee500b2207349ae70b1db5d7546bd02001b', 'asset': 'ETH', 'id': '0x0e8d3cd4c671a3cbc72055d685e01d091a0cf4027134526aabba5667b73d92ba', 'tax': 0, 'display': 'BILLD · BuilDeFi', 'path': 'ETH → BILLD', 'destination': '池内输出未见代币扣减，另计合约库存', 'scope': '以太坊主网 2026-07-18 10:24:11', 'limit': ''}, 'AETH': {'proxy': '0x0a85df72b8051dadd816a64c94f714efae49fa1c', 'implementation': '0x75ef8a999ec8cbfc1f9529fe5af1b4c697633568', 'hook': '0x803d9db0f5dc76591663c1991fe4f0ba4156bacc', 'quote': '0x0000000000000000000000000000000000000000', 'token': '0x090b3b80e51265e57a808793bc979fdf7f70de04', 'asset': 'ETH', 'id': '0x8b58b8cdac44c450ffd08888ed22e80f1735f53e90c564cc9778cbc024fb449c', 'tax': 20000, 'display': 'AETH · BuilDeFi', 'path': 'ETH → AETH', 'destination': '池内输出扣除 2%，另计合约库存', 'scope': '以太坊主网 2026-07-19 01:51:59', 'limit': '一笔目标池输出为零的事件已排除。'}, 'SREY0X': {'proxy': '0x995ff0c800eb8ab63da914cd5a63f461f4b25fc2', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0xf19308f923582a6f7c465e5ce7a9dc1bec6665b1', 'token': '0xb65899787dad4e89e51788fad8a152726cb3c4dd', 'asset': 'TITANX', 'id': '0x86c7d11242f66801f08cb4c3fbcb104df2251cb625a266d50771556b5fffa203', 'tax': 88800, 'display': 'Srey0x · BuilDeFi', 'path': 'ETH（包装为 WETH） → TITANX → Srey0x', 'destination': '池内输出扣除 8.88%，另计合约库存', 'scope': '以太坊主网 2026-07-24 21:30:35', 'limit': '一笔目标池输出为零的事件已排除。第二版代理的实现源码未配对，逐笔按部署代码与调用复核。'}, 'BSX': {'proxy': '0x30df2285ad9558c67056e8927dc9699fddf4622e', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x4ee092e12f1ca20684f416008f14baa1e86cc660', 'token': '0x90a8351a14b2fb818dac9af30452ecbb74875d5b', 'asset': 'TXS', 'id': '0xe6d6228aa8cc589be06e72bc2bf4ed0a3ec7e0acdcffd519f977333b3f817c22', 'tax': 33300, 'display': 'BSX · BuilDeFi', 'path': 'ETH（包装为 WETH） → TITANX → TXS → BSX', 'destination': '池内输出扣除 3.33%，另计合约库存', 'scope': '以太坊主网 2026-09-03 22:28:47', 'limit': '第二版代理的实现源码未配对，逐笔按部署代码与调用复核。'}, 'ALXNDRIA': {'proxy': '0xc33f10d36338a747e1b5aa5a9660f373d2dfff70', 'implementation': '0xc0b57955e49f6cb13b616163e6759f932cb53631', 'hook': '0xa6d34d6ac8be369072ccacc6700c1a7363997acc', 'quote': '0x882d6e62e87f129cd058d4bd49dcd86811d73721', 'token': '0xcee4f4221400c3126b42814cd12da1408cabd40e', 'asset': 'ERIKX', 'id': '0x089e1e151228a921d00bd94f25eae216a607b1cf8c3fed8dd865450878134b58', 'tax': 0, 'display': 'ALXNDRIA · BuilDeFi', 'path': 'ETH（包装为 WETH） → TITANX → DRAGONX → ERIKX → ALXNDRIA', 'destination': '池内输出未见代币扣减，另计合约库存', 'scope': '以太坊主网 2026-09-20 16:06:59', 'limit': '第二版代理的实现源码未配对，逐笔按部署代码与调用复核。'}}
def check(x):
    if not x:raise ValueError('BuilDeFi terminal pool, funding or settlement mismatch')
def money(v):
    with localcontext()as c:
        c.prec=85
        return format(D(v)/10**18,'f')
@lru_cache(maxsize=5)
def trusted(symbol):
    f=Path(__file__).resolve().parents[1]/RUN/symbol.lower()
    return {(r['tx'],r['log']):r for r in records(f,'swaps')}
def leg(s,r):
    p=PROJECTS[s]
    check(r['symbol']==s and r['v']=='bdefi-46.1'and r['kind']=='direct'and r['chain']=='1'and not r['flag'])
    check(r['payer']==r['entry']==r['recipient']==p['proxy']and r['implementation']==p['implementation']and r['registry']==CORE and r['route']==ROUTE)
    check(r['hook']==p['hook']and r['input_token']==p['quote']and r['output_token']==p['token'])
    check(r['pool']==P and r['pool_id']==p['id']and r['pool_url']=='https://app.uniswap.org/explore/pools/ethereum/'+p['id'])
    check(r['input']==p['asset']and r['output']==s and r['input_decimals']==r['output_decimals']=='18'and r['protocol']=='Uniswap V4')
    check(r['url']==E+'tx/'+r['tx']+'#eventlog'and r['fee_ppm']=='10000'and r['spacing']=='200')
    check(r['pool_call'].startswith(r['route_call']+'.')and r['zero_for_one']==str(int(p['quote']<p['token'])))
    order=[int(r[k])for k in ('log','received_via','received_log','burn_log','event_log')]
    check(order==sorted(set(order)))
    spent,refund,cost,real,net,gross,tax,received,inventory,burn=[int(r[k])for k in 'operator_budget_raw refund_raw paid_raw settled_raw route_raw amount_raw tax_raw received_raw inventory_raw burn_raw'.split()]
    check(spent==net+refund and net>0 and 0<=refund<=spent*int(r['operator_cap_bps'])//10000)
    check(real>=cost>0 and real-cost==int(r['extra_in_raw']) and gross>0 and inventory>=0)
    check(gross+int(r['extra_out_raw'])==received+tax and received>0 and burn==received+inventory)
    check(tax==gross*int(r['tax_ppm'])//10**6 and int(r['tax_ppm'])==p['tax'] and bool(tax)==bool(r['tax_log']))
    check(r['variant']==('split'if int(r['extra_out_raw'])else'standard')and bool(int(r['extra_out_raw']))==bool(r['extra_log']))
    if p['quote']==ZERO:check(real==net)
    else:check(int(r['n_hops'])>=2)
    with localcontext()as c:
        c.prec=85
        check(D(r['paid'])*10**18==cost and D(r['amount'])*10**18==gross)
        a,b=D(r['sqrt0']),D(r['sqrt1'])
        if r['zero_for_one']=='1':x,y,m=D(2**192)/a**2,D(2**192)/b**2,((a/b)**2-1)*100
        else:x,y,m=a**2/D(2**192),b**2/D(2**192),((b/a)**2-1)*100
        check(D(r['before'])==x and D(r['after'])==y and D(r['move_pct'])==m)
    return dict(pool=P,poolId=p['id'],poolUrl=r['pool_url'],pos=int(r['log']),input=p['asset'],output=s,paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    check(s in PROJECTS and e['kind']=='direct')
    r=trusted(s).get((e.get('id'),str(l.get('pos'))))
    check(r and e['block']==int(r['block'])and e['time']==r['utc']and e['url']==r['url']and l==leg(s,r))
def join(root,by):
    for s,p in PROJECTS.items():
        check(not by.get(s,{}).get('events'))
        f=root/RUN/s.lower();cp=json.loads((f/'checkpoint.json').read_text())
        check(cp['chain']==1 and cp['rule']=='bdefi-46.1'and cp['pool_id']==p['id'])
        for fn,digest in cp['sha'].items():check(hashlib.sha256((f/fn).read_bytes()).hexdigest()==digest)
        raw={r['tx']:r for r in records(f,'transactions')}
        market={(r['tx'],r['log']):r for r in records(f,'market')if r['assigned']=='True'}
        flow={(r['tx'],r['log']):r for r in records(f,'flow')}
        expense={(r['tx'],r['log']):r for r in records(f,'ledger') if r['kind']=='expense'}
        hops={}
        for r in records(f,'hops'):hops.setdefault(r['tx'],[]).append(r)
        split={(r['tx'],r['log']):r for r in records(f,'split')}
        dropped={r['tx']for r in records(f,'exceptions')}
        check(dropped.isdisjoint(raw))
        out=[];qty=paid=0
        for r in records(f,'swaps'):
            h=r['tx'];m=market.pop((h,r['log']));t=raw.pop(h)
            check(all(r[k]==v for k,v in t.items()))
            check(m['hash']==r['hash'] and m['output']==r['amount_raw']and m['cost']==r['paid_raw'])
            check(m['sqrt0']==r['sqrt0']and m['sqrt1']==r['sqrt1']and m['fee_ppm']==r['fee_ppm']and m['sender']==r['router'])
            a=flow[h,r['received_log']];b=flow[h,r['burn_log']];d=expense[h,r['event_log']]
            check(a['sender']==ROUTE and b['sender']==a['recipient']==p['proxy']and b['recipient']==ZERO)
            check(a['raw']==r['received_raw']and b['raw']==r['burn_raw']and b['after']=='0')
            check(-int(d['delta'])==int(r['operator_budget_raw']))
            legs=hops[h]
            check(len(legs)==int(r['n_hops'])and legs[0]['real']==r['route_raw'])
            check(all(a['received']==b['real']and a['output']==b['input']for a,b in zip(legs,legs[1:])))
            check(sum(j['final']=='True'for j in legs)==1 and legs[-1]['log']==r['log']and legs[-1]['out']==r['amount_raw'])
            qty+=int(r['amount_raw']);paid+=int(r['paid_raw'])
            note=f"预算 {money(r['operator_budget_raw'])} ETH，操作员补偿 {money(r['refund_raw'])} ETH。"
            x=split.pop((h,r['log']))
            check(x['variant']==r['variant'] and x['pool_id']==p['id'] and x['gross']==r['amount_raw'] and x['pool_cost']==r['paid_raw'])
            check(x['supply']==r['extra_out_raw'] and x['tax']==r['tax_raw'] and x['received']==r['received_raw'])
            check(int(x['input_tax'])+int(x['to_hook'])==int(r['extra_in_raw']) and int(x['input_tax'])==int(r['settled_raw'])*int(x['input_tax_bps'])//10000)
            if int(x['input_tax']):note+=f"末段输入扣减 {money(x['input_tax'])} {p['asset']}。"
            if int(x['to_hook']):note+=f"另有 {money(x['to_hook'])} {p['asset']} 支付给 Hook。"
            if len(legs)>1:note+=f"经过 {len(legs)} 个池，图中只计末段。"
            if int(r['extra_out_raw']):note+=f"Hook 额外交付 {money(r['extra_out_raw'])} {s}，与池内输出分开。"
            if int(r['tax_raw']):note+=f"输出扣减 {money(r['tax_raw'])} {s}。"
            note+=f"到账 #{r['received_log']}，实收 {money(r['received_raw'])} {s}，销毁 #{r['burn_log']}，回购事件 #{r['event_log']}。"
            if int(r['inventory_raw']):note+='另有旧库存销毁，已剔除。'
            out.append(dict(id=h,time=r['utc'],block=int(r['block']),url=r['url'],label='指定执行人触发回购销毁',kind='direct',legs=[leg(s,r)],note=note))
        check(len(split)==len(dropped) and {x[0]for x in split}==dropped and all(int(x['gross'])==0 for x in split.values()))
        edges=list(records(f,'edges'))
        check(not raw and not market and len(out)==cp['count'] and edges[-1]['hash']==cp['hash'])
        check(sum(int(i['paid'])for i in edges)==paid and sum(int(i['gross'])for i in edges)==qty)
        a='../'+RUN+s.lower()+'/'
        by[s]=dict(symbol=s,name=p['display'],chain='Ethereum',kind='direct',
          rule='注册合约指定操作员，由操作员选择预算、最少收币量与截止时间。合约检查可用资金和补偿上限。样本多在 UTC 零点附近，可能跳日或拆单。',
          path=p['path']+'。剔除操作员补偿、前置换汇及 Hook 单独交付，图中只计目标池的真实成交。',
          destination=p['destination']+'。回购合约收到后销毁。池内输出和买方实收分别列在交易详情。',
          scope=p['scope']+' 至 '+cp['through'].replace('T',' ')[:19]+' UTC。'+p['limit']+'未启用监控。',
          actors=[dict(label=k,address=x,url=E+'address/'+x+'#code')for k,x in [('回购代理',p['proxy']),('执行实现',p['implementation']),('路由',ROUTE),('目标代币',p['token']),('池规则',p['hook'])]],
          source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=out)
