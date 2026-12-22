"""Only admit continuous OETH → OGN settlement paths, with separate net delivery."""
from decimal import Decimal,localcontext
import json
from buyback_v031 import index,records
RUN='research/buyback_paths/runs/20261221T162752Z-10/paths/ogn/'
POOL='0x56a344f1aa03943f536b94436de6a6e10116cf86'
DEST='0x7609c88e5880e934dd3a75bcfef44e31b1badb8b'
COW='0x9008d19f58aabd9ed0d60971565aa8510560ab41'
BUYERS={'harvester':'0x637c509383ec7da55c19a3dbf3227c1bb8a89151','operator':'0xbb077e716a5f1f1b63ed5244ebff5214e50fec8c'}
NAMES={'harvester':'协议分账','operator':'运营账户分期单'}
def project(folder):
    checks=json.loads((folder/'checks.json').read_text())
    if checks['full']!=checks['replayed'] or len(checks['counter_tests'])!=18:raise ValueError('OGN checks')
    def lookup(name,log='log'):
        return {(t['tx'],t[log]):t for t in records(folder,name)}
    market=lookup('market')
    orders=lookup('orders','order')
    payments=lookup('payments')
    credits=lookup('credits')
    planned={t['tx']:t for t in records(folder,'calendar') if t['strict']=='True'}
    excluded={r['tx'] for r in records(folder,'unmatched')}
    events=[]
    for r,l in index(folder):
        h=r['tx'];m=r['method'];a=BUYERS[m]
        if r['chain']!='1' or h in excluded or r['kind']!='linked' or r['buyer']!=a or (l['pool'],l['input'],l['output'])!=(POOL,'OETH','OGN'):raise ValueError('OGN exclusion')
        def check_path(field,start,end):
            path=r[field+'_path'].split('>');logs=list(map(int,r[field+'_logs'].split('>')))
            if len(path)!=len(set(path)) or path[:len(start)]!=start or path[-len(end):]!=end or len(logs)+1!=len(path) or sorted(set(logs))!=logs:raise ValueError('OGN provenance')
            return logs
        ins=check_path('input',[a,COW],[POOL])
        outs=check_path('output',[POOL],[COW,DEST])
        if not int(r['order_log'])<ins[0]<=ins[-1]<outs[0]<int(r['log'])<outs[-1]:raise ValueError('OGN sequence')
        sale=market.pop((h,r['log']))
        z=orders.pop((h,r['order_log']))
        pay=payments.pop((h,str(ins[0])))
        got=credits.pop((h,str(outs[-1])))
        if z['buyer']!=a or z['asset']!='OETH' or z['status']!='linked' or pay['buyer']!=a or pay['to']!=COW or got['sender']!=COW or r['receiver']!=DEST:raise ValueError('OGN buyer')
        if any(x['block']!=r['block'] for x in (sale,z,pay,got)) or any(x['block_hash']!=r['block_hash']for x in (z,pay,got)):raise ValueError('OGN chain')
        with localcontext() as ctx:
            ctx.prec=90
            dx,dy=map(int,(sale['oeth'],sale['ogn']))
            if dx!=Decimal(l['paid'])*10**18 or dy!=Decimal(l['amount'])*10**18 or int(r['target_pre'])-int(r['target_post'])!=dy or int(r['quote_post'])-int(r['quote_pre'])!=dx:raise ValueError('OGN reserve')
            if not (int(z['sell_raw'])==Decimal(pay['sold'])*10**18==Decimal(r['order_paid'])*10**18>=dx and int(z['buy_raw'])==Decimal(got['received'])*10**18==Decimal(r['received'])*10**18<=dy):raise ValueError('OGN amounts')
            for side,key in [('pre','before'),('post','after')]:
                scale=int(r['scale_pre']if side=='pre'else r['scale'])
                if abs(Decimal(l[key])*scale*int(r['gp_'+side])/10**36-1)>Decimal('1e-18'):raise ValueError('OGN price')
            if abs((Decimal(l['after'])/Decimal(l['before'])-1)*100-Decimal(r['move_pct']))>Decimal('1e-15'):raise ValueError('OGN price move')
        suffix=''
        if m=='operator':
            plan=planned.pop(h)
            if plan['ctx']!=r['condition'] or plan['expiry']!=r['expiry']:raise ValueError('OGN schedule')
            suffix=f" 第 {plan['part']} / {plan['n']} 期，窗口开启后 {plan['delay_s']} 秒成交。"
        note=f"订单 #{r['order_log']} 支付 {r['order_paid']} OETH。池收付 #{ins[-1]} / #{outs[0]}。奖励账户 #{outs[-1]} 实收 {r['received']} OGN，与池付相差 {r['extra_ogn']} OGN。{suffix}"
        events.append(dict(time=r['utc'],block=int(r['block']),id=h,url=r['url'],kind='linked',label='第三方 · '+NAMES[m],note=note,legs=[l]))
    if planned or any(v['status']=='linked' for v in orders.values()) or len(events)!=checks['matched']:raise ValueError('OGN coverage')
    base='../'+RUN
    return dict(symbol='OGN',chain='Ethereum',name='Origin Protocol',kind='linked',
        rule='协议分账后由授权机器人提交订单。运营账户还会公开分期订单，规定每期金额、最低收币量和时间窗。两类订单都由 CoW 求解器选池。',
        path='OETH → CoW 结算 → Curve 双币池 → OGN 经结算交付。只计单订单且两侧转账连续、无其他来源的成交。',
        destination='OGN 进入 xOGN 奖励资金合约。统计按池付毛额，点击明细可见奖励账户净收。分叉转账、其他投入币和无明确池的订单单列。',
        scope=f"2026-11-01 至 12-21 16:03 UTC。两个账户共 {checks['orders']} 张 OGN 订单，其中 {len(events)} 笔通过该池严格核验。计划未锁定池，未启用监控。",
        actors=[dict(label=name,address=addr,url='https://etherscan.io/address/'+addr+'#code')for name,addr in [(NAMES[m],v)for m,v in BUYERS.items()]+[('奖励合约',DEST)]],
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=json.loads((folder/'markers.json').read_text()),events=events,
        channels=[dict(name=NAMES[k],guide=base+k+'/图解.md',chart=base+k+'/scatter.html') for k in NAMES])
def join(root,by):
    if 'OGN'in by:raise ValueError('duplicate OGN')
    by['OGN']=project(root/RUN)
