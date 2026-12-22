"""Create the local per-project and per-pool acceptance ledger from the actual web chunks."""
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
IN=ROOT/'data/amm-buybacks'
OUT=ROOT/'outputs/amm-buybacks'
def clock(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
def short(tx):
    return tx[:10]+'…'+tx[-6:] if len(tx)>22 else tx
def link(text,url):
    if url.startswith('../'):url='../'+url
    return '['+text+']('+url+')'
def main():
    projects=json.loads((IN/'catalog.json').read_text())['projects']
    OUT.mkdir(parents=True,exist_ok=True)
    table=['|项目|口径|池数|独立交易|成交腿|有价腿|样本首末日或排除依据 · UTC|核验样本|',
           '|---|---|---:|---:|---:|---:|---|---|']
    labels=dict(direct='直接',linked='关联',burn='销毁',book='订单簿',transfer='转账',
                unknown='待核',index='现货索引',test='测试',disclosure='披露')
    rows=[]; detail=[]; total=0
    for p in projects:
        s=p['symbol']
        trades=[]
        for m in p['months']:
            b=(IN/s/(m['key']+'.json')).read_bytes()
            if hashlib.sha256(b).hexdigest()[:16]!=m['version']:raise ValueError(m)
            trades.extend(json.loads(b))
        total+=len(p['months'])
        example=p.get('example')
        tx=p.get('exampleId','')
        if trades:
            t,tx,block,kind,label,note,url,legs=trades[-1]
            example=url or 'https://etherscan.io/tx/'+tx+'#eventlog'
            period=clock(trades[0][0])[:10]+' 至 '+clock(t)[:10]
        else:
            period=p['scope']
        count=sum(len(t[7]) for t in trades)
        priced=sum(l[4] is not None for t in trades for l in t[7])
        sample=link(short(tx) if tx else '线索',example or p['source'])
        values=[len(p['pools']),len(trades),count,priced if priced else '—'] if trades else ['—']*4
        preview=link(s,'http://127.0.0.1:8876/web/#buybacks/'+s)
        table.append('|'+ '|'.join(map(str,[preview,labels[p['kind']],*values,period,sample]))+'|')
        detail.extend(['',f"## {s} · {p['chain']}",'',p['rule']+' '+p['path']+' '+p['destination'],'',p['scope']+' '+link('核查材料',p['source']),''])
        if p.get('guide'):
            detail.append(' · '.join(link(t,p[k]) for k,t in [('guide','图解'),('chart','散点图'),('pack','数据包')]))
            detail.append('')
        if not trades:
            if example:detail.append('排除样本 '+link(tx or '入口',example))
            continue
        detail.extend(['|池地址或池 ID|方向|独立交易 / 腿|有价腿|最新样本 · 区块或 slot · 位置|',
                       '|---|---|---:|---:|---|'])
        for i,pool in enumerate(p['pools']):
            items=[(t,l) for t in trades for l in t[7] if l[0]==i]
            n=len({t[1] for t,l in items})
            nprice=sum(l[4] is not None for t,l in items)
            (t,h,block,k,label,note,url,_),(_,pos,paid,amount,move,before,after)=items[-1]
            url=url or 'https://etherscan.io/tx/'+h+'#eventlog'
            pid=pool['poolId'] or pool['address']
            direction=pool['input']+' → '+pool['output']
            poolLink=link(short(pid),pool['url'])
            detail.append(f"|{poolLink}|{direction}|{n} / {len(items)}|{nprice or '—'}|{link(short(h),url)} · {block} · {pos}|")
            rows.append(dict(symbol=s,chain=p['chain'],kind=k,contract=pool['address'],pool_id=pool['poolId'],
                program=pool.get('program'),vaults=' / '.join(pool.get('vaults',[])),pool_url=pool['url'],
                first_utc=clock(items[0][0][0]),last_utc=clock(t),distinct_tx=n,legs=len(items),priced_legs=nprice or None,
                tx_or_signature=h,tx_url=url,block_or_slot=block,log_or_instruction=pos,
                input=pool['input'],paid=paid,output=pool['output'],received=amount,
                price_before=before,price_after=after,move_pct=move,reason=label,detail=note))
    with (OUT/'pools.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader();writer.writerows(rows)
    intro=['# 回购计划与执行 · 本地网页验收','',
        '[网页入口](http://127.0.0.1:8876/web/#buybacks/SKY) · [完整池地址、样例哈希和金额](pools.csv) · [验收和续跑](progress.md) · [分片清单](../../data/amm-buybacks/catalog.json)','',
        'SKY、MKR、RAY、FLUID 有协议执行端到池的直接证据。RAY 为离散抽样，FLUID 按可定位的池端毛额展示。UNI 兑换参与者自购、CoW 多方结算及归属尚待核实的账户成交只列关联。PUMP 的候选地址来自公开地址表，逐笔依据来自链上指令和金库余额。JUP 仅能确认向 Litterbox 交付。','',
        '每个项目按哈希或签名去重，仅计买到目标币的成交腿。一笔可跨多个池，不能把各池交易数相加。仅有真实前后边际价时计算每腿涨幅，公式为（后价 ÷ 前价 − 1）× 100%。同笔卖回、手续费及后续交易可能影响净结果。缺数据以 — 表示。日期表示首末样本，不保证连续，逐币检查范围见下。排除行的链接用于核对反例。','',
        f'本批共 {len(projects)} 个项目、{len(rows)} 个项目与池的组合、{total} 个按月分片。首页默认该币样本末 30 日，也可选择全页区间。','']
    (OUT/'README.md').write_text('\n'.join(intro+table+detail+['']),encoding='utf-8')
    print('\n'.join(table[:12]))
if __name__=='__main__':main()
