"""DNA V4. Separate claim spend, platform fee, swap, and any previous inventory."""
import hashlib,json
from pathlib import Path
from decimal import Decimal as D,localcontext
from functools import lru_cache
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
RUN='research/buyback_paths/runs/20261222T094905Z-44/paths/dna/'
B='0x3b8f6145655c5d0da40b9e98df67378c9bca2a18'
T='0x39772d019ed525f667a7cbbf8e64b07120378402'
H='0xc724dd91b41069782a1b3d19a89b1248d2c4bfff'
P='0x000000000004444c5dc75cb358380d2e3de08a90'
ID='0xf6187f124e9aca0628d50a59d1c81538a4f961edee92227af5145f1e9f0ca370'
PL='0x5c7c5f535a86f551f13ed022b8962dbe1cd12cfb'
E='https://etherscan.io/'
def check(v):
    if not v:raise ValueError('DNA pool, fee, claim payment, inventory or limit mismatch')
@lru_cache(maxsize=1)
def verified():
    return {(i['tx'],i['log']):i for i in records(Path(__file__).resolve().parents[1]/RUN,'swaps')}
def leg(r):
    check(r['v']=='DNA-44.1'and r['symbol']=='DNA'and r['chain']=='1'and r['kind']=='direct'and not r['flag'])
    check(r['url']==E+'tx/'+r['tx']+'#eventlog'and r['pool']==P and r['pool_id']==ID and r['pool_url']=='https://app.uniswap.org/explore/pools/ethereum/'+ID)
    check(r['hook']==H and r['selector']=='0xc33fb877' and r['entry']==r['payer']==r['recipient']==B)
    check(r['platform']==PL and r['input']=='ETH'and r['input_token']=='0x'+'0'*40 and r['output']=='DNA'and r['output_token']==T)
    check(r['protocol']=='Uniswap V4'and r['fee_ppm']=='0'and r['input_decimals']==r['output_decimals']=='18')
    check(all(r[i].startswith(r['callback']+'.')for i in ['pm_swap','claim_call','take_call']))
    check(all(r[i].startswith(r['order_call']+'.')for i in ['callback','burn_call']))
    logs=[int(r[i]) for i in ['log','platform_log','tax_log','payment_log','received_log','burn_log','event_log']]
    check(logs==sorted(set(logs)))
    qty,cost,spent,fee,inv=[int(r[i]) for i in 'amount_raw paid_raw spent_raw platform_raw inventory_raw'.split()]
    check(qty+inv==int(r['burn_raw'])and inv>=0 and spent==cost+fee and cost>0 and fee==(cost*3000+996999)//997000)
    budget=int(r['max_input_raw'])
    check(budget==min(int(r['claims_before']),10**18)and budget>=10**12 and budget>=spent>0)
    check(int(r['claims_before'])==spent+int(r['pending_raw']) and budget-spent==int(r['unused_raw']))
    a0,b0,limit=int(r['sqrt0']),int(r['sqrt1']),int(r['limit'])
    check(a0>b0>=limit==max(a0*9975//10000,4295128740))
    g=budget*997000//1000000
    net=(g-64)*999000//1000000-128
    target=(net*limit//2**96)*limit//2**96-2**32-64
    check(0<qty<=target==int(r['target_raw']) and r['partial']==str(qty<target))
    check(r['hit_limit']==str(b0==limit)and (qty==target or b0==limit))
    with localcontext() as c:
        c.prec=85
        check(D(r['paid'])*10**18==cost and D(r['amount'])*10**18==qty)
        a,b=D(a0),D(b0)
        check(D(r['before'])==D(2**192)/a**2 and D(r['after'])==D(2**192)/b**2)
        check(D(r['move_pct'])==((a/b)**2-1)*100)
    return dict(pool=P,poolId=ID,poolUrl=r['pool_url'],pos=int(r['log']),input='ETH',output='DNA',paid=r['paid'],amount=r['amount'],before=r['before'],after=r['after'],move=float(r['move_pct']))
def check_leg(e,l,s):
    r=verified().get((e.get('id'),str(l.get('pos'))))
    check(r and s=='DNA'and e['kind']=='direct'and e['block']==int(r['block'])and e['time']==r['utc']and e['url']==r['url']and l==leg(r))
def join(root,by):
    check(not by.get('DNA',{}).get('events'))
    f=root/RUN;cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['executor_deployed']==26170311 and cp['pool_id']==ID)
    for name,h in cp['sha'].items():check(hashlib.sha256((f/name).read_bytes()).hexdigest()==h)
    txs={i['tx']:i for i in records(f,'transactions')}
    m={(i['tx'],i['log']):i for i in records(f,'market') if i['assigned']=='True'}
    flow={(i['tx'],i['log']):i for i in records(f,'flow')if i['kind']!='inventory'}
    claims={(i['tx'],i['log']):i for i in records(f,'claims')if i['action']=='spent'}
    out=[];paid=amount=0
    for z in records(f,'swaps'):
        h=z['tx'];t=txs.pop(h);q=m.pop((h,z['log']));y=flow.pop((h,z['burn_log']));c=flow.pop((h,z['received_log']));d=claims.pop((h,z['payment_log']))
        check(all(z[k]==v for k,v in t.items()))
        check(q['hash']==z['hash']==y['hash']==c['hash']==d['hash'] and q['sender']==B)
        check(q['sqrt0']==z['sqrt0']and q['sqrt1']==z['sqrt1']and q['lp_fee_ppm']==z['fee_ppm'])
        check(y['sender']==B and y['recipient']=='0x'+'0'*40 and y['value_raw']==z['burn_raw'])
        check(c['value_raw']==z['amount_raw']and c['before']==z['inventory_raw'] and c['sender']==P and c['recipient']==B)
        check(int(z['paid_raw'])==-int(q['delta0'])and z['amount_raw']==q['delta1'])
        check(d['raw']==z['spent_raw']and d['before']==z['claims_before']and d['after']==z['pending_raw']and d['sender']==d['caller']==B)
        paid+=int(z['paid_raw']);amount+=int(z['amount_raw'])
        note=f"权益付款 #{z['payment_log']}，到账 #{z['received_log']}，销毁 #{z['burn_log']}，回购事件 #{z['event_log']}。"
        note+=f"含平台费扣减 {D(z['spent_raw'])/10**18:f} ETH。"
        if z['partial']=='True':note+='触及价格上限后部分成交，余款保留。'
        if int(z['block'])==26685127:
            check(z['log']=='371'and z['partial']=='False')
            note+='同一交易还含外部买入 #367、加仓 #369、撤仓 #378 和反向卖出 #380，均未计入回购。'
        if int(z['inventory_raw']):note+='额外库存销毁已剔除。'
        out.append(dict(id=h,time=z['utc'],block=int(z['block']),url=z['url'],label='协议在池内买入并销毁',kind='direct',legs=[leg(z)],note=note))
    edges=list(records(f,'edges'))
    check(not txs and not m and not flow and not claims and len(out)==cp['count'])
    check(sum(int(i['paid'])for i in edges)==paid and sum(int(i['amount'])for i in edges)==amount)
    check(edges[-1]['hash']==cp['hash']and int(edges[-1]['end'])==cp['end'])
    a='../'+RUN
    by['DNA']=dict(symbol='DNA',name='DNA',chain='Ethereum',kind='direct',
        rule='任何人可触发，至少间隔一小时。最多动用 1 ETH，触及池价上限后停止。10 月 18 日至 12 月 22 日之间有足额余额，仍等了约 65 天。',
        path='池内 ETH 权益来自发行初期扣款和交易费用分成。只在固定 ETH / DNA 池买入。平台另收 0.3%，图中只计实际参与兑换的金额。',
        destination='执行合约收到 DNA 后销毁全部持币。只认同次到账量，独立核对额外库存。11 月全月未见成交。',
        scope='以太坊，2026-10-11 建池至 '+cp['through'].replace('T',' ')[:19]+' UTC。12 月 22 日恢复后核到 5 笔，频率不稳定。可手动更新，未开启监控。',
        actors=[dict(label=n,address=v,url=E+'address/'+v+'#code') for n,v in [('支付和销毁',B),('代币',T),('池费规则',H),('池管理器',P),('费用金库','0xe070e4aa216b17d7777c893307af079ad61e0ca7')]],
        source=a+'核验.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=out)
