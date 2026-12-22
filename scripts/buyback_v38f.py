"""Arc FAZE · distinguish native USDC outflow, quoted input to the V4 pool, and the caller reward."""
import hashlib,json
from datetime import datetime
from decimal import Decimal as D,localcontext
from pathlib import Path
from functools import lru_cache
from collections import defaultdict
if __package__:from .buyback_v031 import records
else:from buyback_v031 import records
BASE='research/buyback_paths/runs/20261222T034145Z-38/paths/faze/'
RUN=BASE+''
E='https://explorer.arc.io/'
B='0x0379de4b544c6ac8927f4bcf71553a5816af1bd3'
M='0x8366a39cc670b4001a1121b8f6a443a643e40951'
F='0x394d38f807ee0027a182216f5e67a15ae441fa2e'
H='0x47e7936ae9891e61c5123db720593c05de7120cc'
OP='0x14d2fabfb3140bcc39c4563bbc4b22bfe1640a06'
PID='0xd9133187331e20885fd1b4ff2f18b892f94793ddaf808b1db6d4ef29ca58b943'
ID0='0x2b639d2c74ebed5cd7e560547c62fd714b493fc1618ccf65aa8fcf07c182b9f5'
DEAD='0x000000000000000000000000000000000000dead'
NET='Arc'
ZERO='0x'+'0'*40
HISTORY=[(21224019,200,1000,3600),(21232703,200,1000,300),(21918914,1000,2000,300),(22049253,400,1000,300)]
def tx(h):return E+'tx/'+h
def check(ok):
    if not ok:raise ValueError('unproven FAZE funding, market action or settlement')
@lru_cache(maxsize=1)
def verified():
    f=Path(__file__).resolve().parents[1]/RUN
    return {(i['tx'],i['log']):i for i in records(f,'swaps')}
def check_leg(e,l,s):
    z=verified().get((e.get('id'),str(l.get('pos'))))
    check(s=='FAZE' and z and e['kind']=='direct' and e['url']==z['url']==tx(e['id']) and e['block']==int(z['block'])and e['time']==z['utc']and l==leg(z))
def leg(z):
    check(z['chain']=='5042'and z['kind']=='direct'and z['version']=='FAZE38-v1')
    check(z['payer']==z['recipient']==B and z['adapter']==OP and z['to']==DEAD and z['pool']==M and z['pool_id']==PID)
    check(z['pool_url']==tx(ID0)+'?tab=logs&poolId='+PID and z['url']==tx(z['tx']))
    check(z['input_token']==ZERO and z['output_token']==F and z['output']=='FAZE'and z['asset']==z['input']=='USDC' and z['native_decimals']==z['input_decimals']==z['output_decimals']=='18'and z['fee_ppm']=='0')
    seq=[int(z[k])for k in ['send_log','hook_fee_log','swap_log','settle_log','received_log','dead_log','reward_log','burn_log']]
    check(seq==sorted(set(seq))and z['swap_log']==z['log'])
    age=int(z['cp_age'])
    check(30<=age<=900 and int(z['unix'])-int(datetime.fromisoformat(z['cp_utc'].replace('Z','+00:00')).timestamp())==age)
    check(z['cp_url']==tx(z['cp_tx'])and int(z['cp_block'])<int(z['block'])and (int(z['prev_block']),int(z['prev_log']))<(int(z['block']),int(z['log'])))
    version,threshold,cap,cool=max(v for v in HISTORY if v[0]<=int(z['block']))
    check(version==int(z['config_block'])and cool==int(z['cooldown'])and threshold*10**18==int(z['threshold_raw'])and cap*10**18==int(z['cap_raw']))
    check(int(z['bounty_bps'])==30 and int(z['band_bps'])==300)
    got=int(z['amount_raw']);paid=int(z['paid_raw']);spent=int(z['spent_raw']);fee=int(z['hook_fee_raw']);reward=int(z['reward_raw'])
    committed=int(z['committed_raw']);gross=int(z['opening_raw'])+int(z['hook_raw'])+int(z['external_raw'])
    check(gross>=threshold*10**18 and committed==min(cap*10**18,gross)==spent+reward and gross==committed+int(z['closing_raw']))
    check(reward==committed*30//10000 and 0<int(z['hook_fee_bps'])<10000)
    check(fee==(spent*int(z['hook_fee_bps'])+9999)//10000 and spent==fee+paid>0)
    check(got==int(z['received_raw'])==int(z['dead_raw'])>0)
    if z['entry']==B:check(z['selector']=='0x44df8e70'and z['initiator']==z['caller'])
    with localcontext()as c:
        c.prec=90
        for k in ['paid','spent','amount','received','hook_fee','reward','opening','closing']:
            check(D(z[k])*10**18==int(z[k+'_raw']))
        check(D(z['external_in'])*10**18==int(z['external_raw'])and D(z['hook_in'])*10**18==int(z['hook_raw']))
        a=D(2**192)/D(z['sqrt0'])**2;b=D(2**192)/D(z['sqrt1'])**2
        check(0<a<b and abs(a-D(z['before']))<D('1e-55')and abs(b-D(z['after']))<D('1e-55')and abs(100*(b/a-1)-D(z['move_pct']))<D('1e-55'))
    return dict(pool=M,poolId=PID,poolUrl=z['pool_url'],pos=int(z['log']),input='USDC',output='FAZE',paid=z['paid'],amount=z['amount'],before=z['before'],after=z['after'],move=float(z['move_pct']))
def evidence(f):
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==5042 and cp['start']==21224019 and cp['end']==37635751 and cp['rule']=='FAZE38-v1')
    for k,d in cp['sha'].items():check(hashlib.sha256((f/k).read_bytes()).hexdigest()==d)
    orders={z['tx']:z for z in records(f,'transactions')}
    transfers=defaultdict(dict)
    for z in records(f,'transfers'):
        by=transfers[z['tx']]
        check(z['log']not in by)
        by[z['log']]=z
    matches={r['burn_tx']:r for r in records(f,'matches')}
    checkpoints={(r['checkpoint_tx'],r['checkpoint_log']):r for r in records(f,'checkpoints')}
    market={(r['tx'],r['log']):r for r in records(f,'market')if r['assigned']=='1'}
    events=[]
    for z in records(f,'swaps'):
        h=z['tx'];o=orders.pop(h);ls=transfers.pop(h);a=matches.pop(h);ref=checkpoints.get((z['cp_tx'],z['cp_log']));m=market.pop((h,z['log']))
        check(all(z[k]==v for k,v in o.items()))
        check(ref and ref['utc']==z['cp_utc'] and ref['sqrtPriceX96']==z['cp_sqrt'] and a['age']==z['cp_age']and a['checkpoint']==z['cp_tx'] and a['log']==z['burn_log'])
        check(m['hash']==z['hash']and m['sender']==OP and m['pool_id']==PID and m['token_delta']==z['amount_raw']and -int(m['quote_delta'])==int(z['paid_raw'])and m['sqrt']==z['sqrt1'])
        def move(log,u,v,amount,asset='USDC'):
            x=ls[z[log]]
            check(x['hash']==z['hash']and x['asset']==asset and x['sender']==u and x['recipient']==v and x['amount_raw']==z[amount])
        move('send_log',B,OP,'spent_raw')
        move('hook_fee_log',M,H,'hook_fee_raw')
        move('settle_log',OP,M,'spent_raw')
        move('received_log',M,B,'amount_raw','FAZE')
        move('dead_log',B,DEAD,'amount_raw','FAZE')
        move('reward_log',B,z['caller'],'reward_raw')
        incoming=[v for v in ls.values()if v['asset']=='USDC'and v['recipient']==B]
        check(sum(int(u['amount_raw'])for u in incoming if u['sender']==H)==int(z['hook_raw']) and sum(int(u['amount_raw'])for u in incoming if u['sender']!=H)==int(z['external_raw']))
        note=f"记价后 {z['cp_age']} 秒执行。{D(z['spent']):.7f} USDC 付给适配器，扣 {D(z['hook_fee']):.7f} Hook 费后入池。报酬另付 {D(z['reward']):.7f}。到账 #{z['received_log']}，转死地址 #{z['dead_log']}。"
        if int(z['external_raw']):note+=f"同笔另补 {D(z['external_in']):.7f} USDC。"
        events.append(dict(id=h,block=int(z['block']),time=z['utc'],kind='direct',url=z['url'],label='手续费回买 · 转入死地址',note=note,legs=[leg(z)]))
    check(not orders and not transfers and not matches and not market and len(events)==cp['counts']['tx'])
    return events
def join(root,by):
    f=root/RUN;a='../'+RUN
    check(not by.get('FAZE',{}).get('events'))
    events=evidence(f);r=next(records(f,'pools'))
    by['FAZE']=dict(symbol='FAZE',name='Faze',kind='direct',chain=NET,
        rule='外部调用者先记下池价，30 至 900 秒内才有资格触发回买。9 月 21 日调整后门槛为 400 USDC，单次上限 1,000 USDC，两次回买至少相隔 300 秒。资金、价格带与实际调用也会影响成交。',
        path='原生 USDC 经适配器在一个 V4 池换 FAZE。图表用扣除 Hook 费用后的池内金额，执行报酬另列。普通记价、单独领费和其他销毁不计。',
        destination='合约收到 FAZE 后在同笔转入 0x…dEaD。该转账本身不代表总供应量减少。存在同笔外部补款，见明细。',
        scope=f"{r['from_utc'][:10]} 至 2026-12-22 03:43 UTC，{len(events)} 笔，末笔 {events[-1]['time'][:10]}。{r['checkpoints']} 次记价，{r['hits']} 次对应至少一笔购买。从付款合约部署查起。仅覆盖这一个执行合约，未启用监控。",
        actors=[dict(label=k,address=u,url=E+'address/'+u)for k,u in [('付款合约',B),('适配器',OP),('管理器',M),('收费合约',H),('代币',F),('收币地址',DEAD)]],
        source='../'+BASE+'code/入口与边界.md',guide=a+'图解.md',chart=a+'scatter.html',pack=a+'README.md',changes=list(records(f,'changes')),events=events)
