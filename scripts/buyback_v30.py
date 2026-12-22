"""Extend the accepted SKY archive only after checking the same payer, pool and delivery."""
from buyback_v031 import index,records
import json
RUN='research/buyback_paths/runs/20261222T001227Z-30/'
def join(root,by):
    run=root/RUN
    p=by['SKY']
    data=run/'paths/sky'
    cp=json.loads((data/'checkpoint.json').read_text())
    if cp['unmatched_credits'] or len(p['events'])+cp['added']!=cp['rows']:raise ValueError('SKY extension checkpoint')
    previous={(e['id'],str(l['pos'])):l for e in p['events'] for l in e['legs']}
    if len(previous)!=len(p['events']):raise ValueError('SKY duplicate')
    added={r['tx']:r for r in records(data,'confirmed')}
    for row,l in index(data):
        h=row['tx'];key=(h,str(l['pos']));b=int(row['block'])
        if b<=cp['base']:
            old=previous.pop(key)
            if any(l[k]!=old[k]for k in ('paid','amount','pool','move')):raise ValueError('SKY history changed')
            continue
        c=added.pop(h)
        if b>cp['end'] or row['rule']!=cp['rule'] or row['kind']!='direct' or row['chain']!='1':raise ValueError('SKY bounds')
        if (row['payer'],row['receiver'],l['pool'])!=('0x374d9c3d5134052bc558f432afa1df6575f07407','0xbe8e3e3618f7474f8cb1d074a26affef007e98fb','0x2621cc0b3f3c079c1db0e80794aa24976f0b9e3c'):raise ValueError('SKY identity')
        if any(c[k]!=row[k]for k in ('block','utc','paid','amount','move_pct','url')):raise ValueError('SKY amounts')
        p['events'].append(dict(time=row['utc'],id=h,url=row['url'],block=b,kind='direct',label='回购买入 · 新增核验',note=row['flags']+f" · 冷却 {c['hop']} 秒，冷却后 {c['delay_s']} 秒落链，较首个时隙晚 {int(c['delay_s'])-(-int(c['hop'])%12)} 秒。",legs=[l]))
    if previous or added or len(p['events'])!=cp['rows']:raise ValueError('SKY coverage')
    prefix='../'+RUN+'paths/sky/'
    p.update(guide=prefix+'图解.md',chart=prefix+'scatter.html',pack=prefix+'README.md',scope=f"区块 20,663,735 至 {cp['end']:,}，最终确认至 {cp['utc'][:10]} {cp['utc'][11:19]} UTC。原历史 21,324 笔，分批净增 {cp['rows']-21324} 笔。逐笔核对付款、收款、Swap 与相邻 Sync，末日不完整。")
    trials=[r for r in records(data,'forward') if r['method']=='conditional']
    index_by_tx={e['id']:e for e in p['events']}
    for i in trials:
        e=index_by_tx[i['tx']]
        if e['time']!=i['actual'] or e['legs'][0]['paid']!='3300':raise ValueError('SKY trial')
    if len(trials)!=12 or len({r['tx'] for r in trials})!=12:raise ValueError('SKY preregistration')
    exact=sum(r['hit_exact']=='True' for r in trials)
    p['path']+=f' 两组预先登记的 12 笔均在同池支付 3,300 USDS。按上一次实际成交重算，{exact} 笔在首个时隙执行。'
    p['source']=prefix+'README.md'
    for r in records(run,'tails'):
        if r['symbol'] in ('AJNA','SDEX') and r['needs_review']=='False' and int(r['events'])==int(r['credits'])==0:
            by[r['symbol']]['scope']=by[r['symbol']]['scope'].split(' 另复核至 ')[0]+f" 另复核至 {int(r['end']):,}，新增区间未见执行记录。"
