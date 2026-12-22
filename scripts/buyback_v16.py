"""Merge independently supported SUSHI legs by tx, with component-level controls."""
import buyback_v15 as previous
from buyback_v15 import json, D, localcontext, records, index, check, verify_price, TOKEN, SAFE, MAKER, BAR
RUN='research/buyback_paths/runs/20261221T182304Z-16/paths/sushi/'
LABEL=dict(safe='运营多签买入',maker='旧 SushiMaker · 1162 万块',m108='旧 SushiMaker · 1083 万块',m113='旧 SushiMaker · 1135 万块',m115='旧 SushiMaker · 1157 万块',kashi='Kashi 费用转换')
def project(folder):
    prior=folder.parent.parent/'prior'
    obj=previous.project(prior)
    old={e['id']:e for e in obj['events']}
    baseline={(h,str(v['pos'])):v for h,e in old.items()for v in e['legs']}
    proof=json.loads((folder/'checks.json').read_text())
    check(proof['full']==proof['incremental']==proof['repeated'] and proof['overlap'] and len(proof['negative'])>=32,'replay')
    meta={v['pool']:v for f in ['pools','extra'] for v in records(folder,f)}
    paid={(r['tx'],r['log']):r for r in records(folder,'resolved')}
    check(len(paid)==proof['buyer']==proof['recipient'],'two sides')
    conv={(r['tx'],r['event']):r for r in records(folder/'maker','convert')}
    buyers={r['version']:r['address'] for r in records(folder,'contracts')}
    checks={**buyers,'safe':SAFE,'maker':MAKER}
    transactions={v['tx']:v for v in records(folder,'transactions')}
    parts={(v['tx'],v['method']):v for v in records(folder,'portions')}
    bundles={k:[] for k in parts}
    seen=set()
    with localcontext() as ctx:
        ctx.prec=90
        for r,l in index(folder):
            h=r['tx'];k=h,r['log'];m=r['method'];p=meta[r['pool']]
            check(k not in seen and r['kind']=='direct' and r['chain']=='1' and r['output_address']==TOKEN and r['input_address']==p['quote'] and r['input']==p['symbol'] and r['version']==p['version'] and not r['pool_id'],'scope')
            seen.add(k)
            check(all(r[x]==v for x,v in parts[h,m].items()) and r['beneficiary']==BAR and checks[m]==r['buyer'],'component')
            verify_price(r)
            if k in baseline:
                check(m in ('safe','maker') and l==baseline.pop(k),'prior row changed')
            elif m=='maker':
                v=conv[h,r['origin_log']]
                check(v['pool']==r['pool'] and v['swap']==r['log'] and r['payer']==MAKER and r['receiver']==BAR and int(v['bought_raw'])==int(r['amount_raw']),'extended maker')
            else:
                v=paid.pop(k)
                check(v['buyer']==r['payer']==buyers[m] and v['channel']==m and v['pool']==r['pool'] and v['block']==r['block'] and v['amount_raw']==r['amount_raw'] and r['receiver']==BAR,'resolved sender')
                check(v['delivered']==r['receive_log'] and max(map(int,v['pay_logs'].split('|')))<int(r['receive_log'])<int(r['log']) and sum(map(int,v['pay_raw'].split('|')))==int(r['paid_raw']) and int(v['shares'])>0 and v['source_contract'],'delivery and payment')
                check((v['event']==r['origin_log'] if m=='kashi' else v['source_pos']==r['origin_log']),'fee origin')
            bundles[h,m].append(l)
        events=[]
        for h,o in transactions.items():
            ms=o['method'].split('|');ls=[];notes=[]
            for m in ms:
                part=parts[h,m];legs=bundles.pop((h,m))
                check(int(part['legs'])==len(legs) and D(part['bought'])==sum(D(v['amount'])for v in legs) and all(part[k]==o[k]for k in ('block','utc','url','block_hash')),'split')
                ls.extend(legs)
                if h in old and m in ('maker','safe'):notes.append(old[h]['note'])
                else:
                    what='撤出 Kashi 资产后' if m=='kashi' else '赎回 LP 后'
                    notes.append(f"{LABEL[m]} {what}用 WETH 买到 {part['bought']} SUSHI，直接交给 SushiBar。")
            check(len(ls)==int(o['legs']) and D(o['bought'])==sum(D(v['amount'])for v in ls),'combined amount')
            if len(ms)>1:notes.append('同一交易合并计一次，各成交腿均保留。')
            events.append(dict(time=o['utc'],block=int(o['block']),id=h,url=o['url'],kind='direct',label='、'.join(LABEL[m] for m in ms),note=' '.join(notes),legs=sorted(ls,key=lambda v:v['pos'])))
    check(not (baseline or paid or bundles) and len(events)==proof['full']['metrics']['tx'] and len(seen)==proof['full']['metrics']['legs'],'incomplete')
    base='../'+RUN
    obj.update(events=events,rule='运营多签选时和选路。四版 SushiMaker 从 LP 份额换回资产，Kashi 从借贷市场提费。旧合约由外部账户触发，未固定执行日。',
        path='多签经路由拆单，收币后另行转交。旧入口经不同池换成 SUSHI。只计实际买入，剔除 LP 存量和 xSUSHI 赎回。',
        destination='最终向 SushiBar 交币。多签实收与池端毛量有差额。同一笔可含多个买方，按哈希去重。单腿涨幅不能代替整笔变动。',
        scope='主网旧合约自 2026-06-09 起，多签自 07-07 起，至 12-21 17:39 UTC。8 月见旧合约成交，Kashi 仅见 11 月。未启用监控。',
        guide=base+'图解.md',chart=base+'scatter.html',pack=base+'README.md',source=base+'方法.md',changes=json.loads((folder/'markers.json').read_text()),
        channels=[dict(name=v,guide=base+k+'/图解.md',chart=base+k+'/scatter.html')for k,v in LABEL.items()])
    obj['actors'].extend(dict(label=LABEL[n],address=a,url='https://etherscan.io/address/'+a+'#code')for n,a in buyers.items())
    return obj
def join(root,by):
    check('SUSHI' not in by,'duplicate')
    by['SUSHI']=project(root/RUN)
