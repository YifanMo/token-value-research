"""FWA fee router, weekly reward buy and the verified legacy delta in batch 32."""
from functools import lru_cache
from decimal import Decimal as D,localcontext
import json,hashlib
from pathlib import Path
if __package__:from . import buyback_v31 as v1
else:import buyback_v31 as v1
RUN='research/buyback_paths/runs/20261222T005850Z-32/paths/fwa/'
W='0xfee02f50bf7feb405646744deed88b724cd26f35'
S='0x5e238d1d277883e7cce7374de95c1be0dd65f5e0'
T='0x6d770c032c99f6a51f709a98378a329bd6a09c18'
LABEL={'Router':'主费用路由','Weekly':'周奖励','V2':'原 V2'}
def check(ok):
    if not ok:raise ValueError('FWA extra path or historical delta failed reconciliation')
@lru_cache(maxsize=1)
def index():
    return {(i['tx'],i['log']):i for i in v1.records(Path(__file__).resolve().parents[1]/RUN,'additions')}
def check_leg(e,l):
    s=index().get((e['id'],str(l.get('pos'))))
    if not s:return v1.check_leg(e,l)
    check(e['kind']=='direct'and e['url']==v1.tx(e['id'])and e['time']==s['utc'] and e['block']==int(s['block']))
    check(l==leg(s))
def leg(s):
    check(s['version'] in LABEL and s['chain']=='1' and s['kind']=='direct')
    check(s['pool']==v1.V and s['pool_id']==v1.PID and s['pool_url']==v1.POOL)
    check(s['payer']==s['receiver']=={'Router':W,'Weekly':S,'V2':v1.B}[s['version']])
    check(s['input']=='ETH'and s['output']=='FWA'and s['output_token']==v1.F and s['hook']==v1.H and s['fee_to']==T)
    check(int(s['log'])<int(s['fee_sale'])<int(s['credit_log'])<int(s['event']))
    units=int(s['gross_raw']);net=int(s['net_raw']);paid=int(s['paid_raw']);tip=int(s['tip_raw'])
    check(units-net==int(s['hook_fee_raw'])==units//100 and net>0 and net==int(s['burned_raw'])+int(s['purchaser_raw'])+int(s['depositor_raw']))
    check(tip==(paid+tip)//200 and 0<paid+tip<=int(s['cap']))
    if s['version']=='Router':
        check(int(s['purchaser_raw'])==net*int(s['share'])//10000 and s['deposit_log']and s['reward_log'])
    if s['version']=='Weekly':check(net==int(s['purchaser_raw']) and s['epoch']and not s['burn_log'])
    with localcontext()as c:
        c.prec=90
        check(D(s['amount'])*10**18==units and D(s['net'])*10**18==net and D(s['paid'])*10**18==paid)
        p0,p1=[D(2**192)/int(s[k])**2 for k in ('sqrt0','sqrt1')]
        check(abs(D(s['before'])-p0)<D('1e-36')and abs(D(s['after'])-p1)<D('1e-36')and abs((p1/p0-1)*100-D(s['move_pct']))<D('1e-36'))
    return dict(pool=v1.V,poolId=v1.PID,poolUrl=v1.POOL,pos=int(s['log']),input='ETH',output='FWA',paid=s['paid'],amount=s['amount'],before=s['before'],after=s['after'],move=float(s['move_pct']))
def join(root,by):
    f=root/RUN;base='../'+RUN;p=by['FWA']
    cp=json.loads((f/'checkpoint.json').read_text())
    check(cp['chain']==1 and cp['rule']==hashlib.sha256((f/'rule.json').read_bytes()).hexdigest())
    for k,v in cp['sha'].items():check(hashlib.sha256((f/(k+'.csv')).read_bytes()).hexdigest()==v)
    refs={(i['tx'],i['log']):i for i in v1.records(f,'states')}
    trace={(i['tx'],i['log']):i for i in v1.records(f,'calls')}
    delta={(i['tx'],i['log']):i for i in v1.records(f,'old_states')}
    events={e['id']:e for e in p['events']}
    for key,s in index().items():
        h,k=key;v=s['version']
        if v=='V2':
            x=delta.pop(key);check(x['result']=='PASS' and x['paid']==s['paid_raw']and x['burn']==s['burned_raw']and int(x['supply0'])-int(x['supply1'])==int(x['burn']))
        else:
            x=refs.pop(key);t=trace.pop(key)
            check(x['result']==t['result']=='PASS' and x['version']==t['version']==v and t['payer']==s['payer'])
            check(x['spent']==s['paid_raw']and x['reward']==s['tip_raw']and t['swap'] and t['take'] and t['settle']and t['fee_sale'])
            check(int(x['eth0'])+int(x['credited'])==sum(int(x[j])for j in ('eth1','voting','spent','reward')))
            check(int(x['supply0'])-int(x['supply1'])==int(x['burn'])+int(x['other_burn']))
            check(int(x['token1'])-int(x['token0'])==int(x['delta']))
        e=events.setdefault(h,dict(id=h,time=s['utc'],block=int(s['block']),url=v1.tx(h),kind='direct',label='',note='',legs=[]))
        check(e['time']==s['utc']and e['block']==int(s['block'])and e['kind']=='direct'and e['url']==s['url'])
        note=f"{LABEL[v]}日志 {k}，实收 {s['net']} FWA，手续费卖回见 {s['fee_sale']}。"
        if v=='Weekly':note+=f"记入第 {s['epoch']} 周奖励。"
        else:note+=f"销毁 {s['burned']} FWA。"
        e['note']=(e['note']+' '+note).strip()
        e['label']=e['label']+' + '+LABEL[v]if e['label']else'直接回购 · '+LABEL[v]
        e['legs'].append(leg(s));e['legs'].sort(key=lambda l:l['pos'])
    check(not refs and not trace and not delta)
    check(len(events)==cp['full']['tx']and sum(len(i['legs'])for i in events.values())==cp['full']['legs'])
    p.update(events=list(events.values()),guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',
        changes=list(v1.records(f,'changes')),
        rule='任何人可触发。原 V1、V2 每次最多取 1 ETH，主费用路由及周奖励各取至多 0.25 ETH。四个入口分别扣 0.5% 调用奖励，各自每块最多买一次。',
        path='四个入口共用一座 V4 池。V1 免收买入费，其余入口的钩子扣下毛输出的 1% 当场卖回。图上只计买入腿，池内输出为毛量。该池启动后不能加流动性。',
        destination='12 月 1 日主协议改道，新费用的两成给投票奖励，其余用于买入。净收的 FWA 一部分销毁，另一部分转入周奖励。周奖励还用交易手续费直接买币，转来的币不会再计买入。',
        scope='以太坊 · 2026-07-16 至 12-22 00:41:59 UTC。四个入口按哈希去重。新两路仅有 12 月历史，未验证跨月。投票路由仅转 ETH，领奖不计入回购。未启用监控。')
    p['actors'].extend(dict(label=k,address=a,url='https://etherscan.io/address/'+a+'#code')for k,a in [('主费用',W),('周奖励',S),('交易费分账',T)])
    p['channels']=[dict(name=t,guide=base+v+'/图解.md',chart=base+v+'/scatter.html')for v,t in [('v1','V1'),('v2','V2'),('router','主费用'),('weekly','周奖励')]]
