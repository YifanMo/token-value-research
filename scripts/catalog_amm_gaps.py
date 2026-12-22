"""Allow projects with only AMM evidence to appear without inferring financial measurements."""
import json
from datetime import date,timedelta

def pending_metrics(entry,cutoff,archive):
    t=entry['symbol']
    series=archive('series-'+t,json.dumps(dict(ticker=t,rows=[]),separators=(',',':')).encode())
    windows={}
    for n in (7,30,90,365):
        start=(date.fromisoformat(cutoff)-timedelta(days=n-1)).isoformat()
        windows[str(n)]={k:dict(start=start,end=cutoff,days=n,complete=False,coverage_days=0,observed_usd=None,usd=None) for k in ('fees','revenue','holders','comparison_only')}
    note='仅核对了链上交易。财务指标与释放数据尚未覆盖。'
    return dict(ticker=t,name=entry['name'],market=dict(market_cap=None,fully_diluted_valuation=None),windows=windows,
        capture=dict(stat_label='未覆盖',stat_note=note),data_sources=[],
        catalog_metrics=dict(series=series,market_note=note,revenue_note=note,scope='unknown',
            supply=dict(label='未覆盖',tokens=None,tokens_30=None,tokens_90=None,sources=[])))

def append_missing(entries):
    import catalog_metrics as cm
    overview=cm.OUT/'overview.json'
    if not overview.exists():return
    before=overview.read_bytes();value=json.loads(before)
    base=cm.load(cm.DATA/'dashboard-lite.json')
    seen={i['ticker'] for i in base['projects']+value['projects']}
    extra=[pending_metrics(e,value['completed_day_cutoff_utc'],cm.archive) for e in entries if e['symbol'] not in seen]
    if not extra:return
    value['projects']+=extra
    if before!=overview.read_bytes():raise RuntimeError('Catalog changed while building. Retry from latest state.')
    cm.save(overview,value)
    print('仅链上证据，财务指标留空', [x['ticker'] for x in extra])

def refresh_unchanged_daily_proof(entry):
    """Advance an appended AMM month reference only when every frozen financial observation is identical."""
    import catalog_metrics as cm
    path=cm.OUT/'overview.json'
    if not path.exists():return
    before=path.read_bytes();index=json.loads(before)
    ticker=entry['symbol']
    item=next((x for x in index['projects'] if x['ticker']==ticker),None)
    if not item or ticker not in cm.PATHS:return
    sources=item['data_sources']
    proof=next((s for s in sources if s['kind']=='holders' and s.get('status')=='derived'),None)
    if not proof:return
    quote=next(s for s in sources if s['kind']=='quote')
    cm.check_source(quote);cm.check_source(proof)
    old=cm.load(cm.ROOT/'web'/proof['response_path'])
    prices={cm.datetime.fromtimestamp(int(r['date']),cm.timezone.utc).date().isoformat():r['prices']
            for r in cm.load(cm.ROOT/'web'/quote['response_path']) if r.get('prices')}
    data=cm.direct_daily(entry,prices,index['completed_day_cutoff_utc'],offline=True)
    if old==data:return
    if {k:v for k,v in old.items() if k!='months'}!={k:v for k,v in data.items() if k!='months'}:
        raise ValueError('Updated executions affect frozen daily amounts. Review the comparison data separately.')
    ref=cm.archive('direct-'+ticker,json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())
    proof.update(ref)
    if path.read_bytes()!=before:raise RuntimeError('Concurrent update of comparison index')
    cm.save(path,index)
