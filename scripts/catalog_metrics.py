#!/usr/bin/env python3
"""Build the local comparison add-on from frozen inputs. Never writes the nine-token snapshot."""
import argparse
import csv
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
OUT = DATA / 'catalog-metrics'
AMM = DATA / 'amm-buybacks'
PRICES = 'https://stablecoins.llama.fi/stablecoinprices'
# Verified scan bounds for a single direct execution path, distinct from first/last trade.
# Exclude the unfinished scan day and the MKR changeover day.
PATHS = {
    'SKY': ('usds', '2024-11-14', '2026-12-20', '../research/sky_history/README.md'),
    'MKR': ('dai', '2023-07-18', '2024-09-16',
            '../research/buyback_paths/runs/20261221T142010Z-04/paths/mkr/README.md'),
}


def load(path):
    return json.loads(path.read_bytes())


def sha(body):
    return hashlib.sha256(body).hexdigest()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()
    tmp = path.with_suffix('.tmp')
    tmp.write_bytes(body)
    tmp.replace(path)


def archive(prefix, body):
    digest = sha(body)
    name = f'raw/{prefix}-{digest}.json'
    dest = OUT / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if sha(dest.read_bytes()) != digest:
            raise ValueError(f'损坏的归档 {dest}')
    else:
        dest.write_bytes(body)
    return {'response_path': '../data/catalog-metrics/' + name, 'sha256': digest}


def check_source(src):
    if not src.get('response_path'):
        return
    path = (ROOT / 'web' / src['response_path']).resolve()
    if ROOT not in path.parents or sha(path.read_bytes()) != (src.get('stored_sha256') or src['sha256']):
        raise ValueError(f'无法核验来源 {path}')


def price_history(offline):
    pointer = OUT / 'quotes.json'
    if not offline:
        try:
            with urllib.request.urlopen(PRICES, timeout=50) as response:
                body = response.read()
            rows = json.loads(body)
            dates = [r['date'] for r in rows if (r.get('prices') or {}).get('usds')]
            if not dates or len(set(dates)) != len(dates):
                raise ValueError('USDS 报价无效')
            if pointer.exists() and max(dates) < load(pointer)['latest']:
                raise ValueError('USDS 报价截止日回退')
            save(pointer, {'kind':'quote', 'url': PRICES, 'latest':max(dates),
                           'retrieved_at':datetime.now(timezone.utc).isoformat(),
                           **archive('quotes', body)})
        except Exception as exc:
            if not pointer.exists():
                raise
            print('保留旧报价', exc, file=sys.stderr)
            save(pointer, {**load(pointer), 'refresh_error': str(exc)})
    src = load(pointer)
    check_source(src)
    rows = load(ROOT / 'web' / src['response_path'])
    return src, {datetime.fromtimestamp(int(r['date']), timezone.utc).date().isoformat():r['prices']
                 for r in rows if r.get('prices')}


def dates(first, last):
    day = date.fromisoformat(first)
    while day <= date.fromisoformat(last):
        yield day.isoformat()
        day += timedelta(days=1)


QUOTE_ASSETS = {
    'usds':'ethereum:0xdc035d45d973e3ec169d2276ddab16f1e407384f',
    'dai':'ethereum:0x6b175474e89094c44da98b954eedeac495271d0f',
    'weth':'ethereum:0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2',
    'usdc':'ethereum:0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48',
}


def contract_prices(currency, first, last, offline=True):
    """Frozen UTC daily quotes for a reviewed settlement range. Never forward-fill."""
    asset = QUOTE_ASSETS[currency]
    days = list(dates(first, last))
    sources, prices = [], {}
    for offset in range(0, len(days), 365):
        chunk = days[offset:offset+365]
        ts = int(datetime.fromisoformat(chunk[0]).replace(tzinfo=timezone.utc).timestamp())
        url = (f'https://coins.llama.fi/chart/{asset}?start={ts}&span={len(chunk)}'
               '&period=1d&searchWidth=1h')
        pointer = OUT / f'quote-{currency}-{chunk[0]}-{chunk[-1]}.json'
        if pointer.exists():
            src = load(pointer)
            check_source(src)
            if src['url'] != url or src['asset'] != asset:
                raise ValueError(f'报价合约或窗口有误 {pointer}')
            body = (ROOT/'web'/src['response_path']).read_bytes()
        elif offline:
            continue
        else:
            with urllib.request.urlopen(url, timeout=40) as response:
                body = response.read()
            src = dict(kind='contract_quote', provider=currency.upper()+' · '+chunk[0]+' 至 '+chunk[-1],
                       retrieved_at=datetime.now(timezone.utc).isoformat(), url=url,
                       asset=asset, **archive('price-'+currency, body))
        item = json.loads(body)['coins'][asset]
        if item['symbol'].lower() != currency or item.get('confidence', 0) < .9:
            raise ValueError(f'无法核实 {asset} 报价')
        for row in item['prices']:
            i = round((row['timestamp'] - ts) / 86400)
            value = row['price']
            if (not 0 <= i < len(chunk) or abs(row['timestamp'] - ts - i*86400) > 3600
                    or type(value) not in (int, float) or not math.isfinite(value) or value <= 0):
                continue
            if chunk[i] in prices:
                raise ValueError(f'重复报价 {asset} {chunk[i]}')
            prices[chunk[i]] = {currency: value}
        if not pointer.exists() and all(day in prices for day in chunk):
            save(pointer, src)
        sources.append(src)
    return sources, prices


def cow_payments():
    # The signed-off ledger reconciles Trade events to both transfers. Pool legs overlap.
    guide = '../research/buyback_paths/runs/20261221T131540Z-02/paths/cow/'
    src = dict(kind='settlements', provider='CoW DAO · 逐笔结算', url=guide+'method.md',
               response_path=guide+'trades.csv',
               sha256='3077cf31a912f693e7dd7b60311777099b9a955c225ee47af08475cb14c51bfb')
    check_source(src)
    fees = '0x22af3d38e50ddedeb7c47f36fab321ec3bb72a76'
    buyback = '0xa2bfc70e63a48bdfc3f8013a44b04b6c33fb8200'
    pairs = {(fees,buyback), (fees,fees), (buyback,buyback)}
    daily = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    seen, orders, trades = set(), set(), defaultdict(list)
    body = (ROOT/'web'/src['response_path']).read_bytes()
    for row in csv.DictReader(io.StringIO(body.decode('utf-8-sig'))):
        paid, received = int(row['weth_raw']), int(row['cow_raw'])
        if (row['tx'] in seen or row['order_uid'] in orders or min(paid, received) <= 0
                or row['chain'] != '1' or row['decimals_each'] != '18'
                or row['linked'] != '协议直接买入' or (row['buyer'], row['receiver']) not in pairs
                or row['settlement'] != '0x9008d19f58aabd9ed0d60971565aa8510560ab41'
                or not 22970000 <= int(row['block']) < 26678856):
            raise ValueError('COW 钱包结算不匹配 '+row['tx'])
        seen.add(row['tx'])
        orders.add(row['order_uid'])
        day = datetime.strptime(row['utc'], '%Y-%m-%dT%H:%M:%SZ').date().isoformat()
        daily[day][0] += 1
        daily[day][1] += Decimal(paid).scaleb(-18)
        daily[day][2] += Decimal(received).scaleb(-18)
        trades[day].append([row['tx'], row['weth'], row['cow']])
    return src, daily, trades


def link_payments():
    guide = '../research/link_reserve/2026-12-19/'
    src = dict(kind='settlements', provider='Chainlink Reserve · 以太坊', url=guide+'README.md',
               response_path=guide+'link-executions.json',
               sha256='ad864adeefe10f1caf62fc95e80e012dfcadbb3859a836e4c4b34a55faf52ba8')
    check_source(src)
    report = load(ROOT/'web'/src['response_path'])
    meta = report['summary']
    src['rpc_archive'] = dict(response_path=guide+'link-ethereum.jsonl.gz', sha256=meta['archive_sha256'],
                              retrieved_at=meta['fetch_end'], provider='以太坊 RPC',kind='rpc')
    check_source(src['rpc_archive'])
    if (meta['chain_id'] != 1 or 'ethereum:'+meta['usdc'] != QUOTE_ASSETS['usdc']
            or meta['reserve'] != '0x9a709b7b69ea42d5eeb1cebc48674c69e1569ec6'):
        raise ValueError('LINK 储备地址或支付资产不匹配')
    daily = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    seen, trades = set(), defaultdict(list)
    for row in report['transactions']:
        if row['kind'] != 'purchase':
            continue  # Direct LINK transfers and the two forwarding hops have no buyback spend.
        day = datetime.fromisoformat(row['utc']).astimezone(timezone.utc).date().isoformat()
        paid, received = Decimal(row['usdc']), Decimal(row['link'])
        if (min(paid, received) <= 0 or row['tx'] in seen or
                not meta['start_block'] <= row['block'] < meta['end_block_exclusive']):
            raise ValueError('LINK 钱包结算不匹配 '+row['tx'])
        seen.add(row['tx'])
        daily[day][0] += 1
        daily[day][1] += paid
        daily[day][2] += received
        trades[day].append([row['tx'], row['usdc'], row['link']])
    expected = {r['date']:[r['tx_count'], Decimal(r['spent_usdc']), Decimal(r['purchased_link'])]
                for r in meta['main']['days_with_activity'] if r['tx_count']}
    if daily != expected or len(seen) != meta['main']['tx_count']:
        raise ValueError('LINK 支付额与逐日核验不符')
    return src, daily, trades


def supplemental_price(day, currency, offline):
    # Match by contract and use the same ±1h UTC boundary as the core dashboard.
    ts = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
    token = QUOTE_ASSETS[currency]
    url = f'https://coins.llama.fi/prices/historical/{ts}/{token}?searchWidth=1h'
    pointer = OUT / f'quote-{day}.json'
    if pointer.exists():
        src = load(pointer)
        check_source(src)
        if src['asset'] != token or src['url'] != url or src['date'] != day:
            raise ValueError(f'历史报价与交易资产不符 {day}')
        body = (ROOT/'web'/src['response_path']).read_bytes()
    elif offline:
        return None, None
    else:
        with urllib.request.urlopen(url,timeout=20) as response:
            body = response.read()
        src = dict(kind='historical_quote',provider=currency.upper()+' · '+day,
                   retrieved_at=datetime.now(timezone.utc).isoformat(),url=url,
                   asset=token,date=day,**archive('price',body))
    item = json.loads(body)['coins'][token]
    if (item['symbol'].lower()!=currency or not (0<item['price']<2) or
            abs(item['timestamp']-ts)>3600 or item.get('confidence',0)<.9):
        raise ValueError('无法核实当日稳定币价格')
    if not pointer.exists():
        save(pointer, src)
    return src, item['price']


def direct_daily(p, prices, cutoff, offline=True):
    """Protocol payments only. Never combine treasury allocations or LP deposits with purchases."""
    ticker = p['symbol']
    currency, first, through, guide = PATHS[ticker]
    daily = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    seen = set()
    months = []
    for m in p['months']:
        path = AMM / ticker / (m['key'] + '.json')
        raw = path.read_bytes()
        rows = json.loads(raw)
        if not sha(raw).startswith(m['version']) or len(rows) != m['n']:
            raise ValueError(f'月度证据不匹配 {path}')
        months.append(dict(key=m['key'], sha256=sha(raw), n=m['n'],
                           path='../data/amm-buybacks/'+ticker+'/'+path.name))
        for ts, tx, block, kind, label, note, url, legs in rows:
            day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
            if tx in seen or kind != 'direct' or len(legs) != 1 or day[:7] != m['key']:
                raise ValueError(f'成交归因异常 {tx}')
            seen.add(tx)
            pool_idx, _, paid, received, *_ = legs[0]
            pool = p['pools'][pool_idx]
            if (pool['input'].lower(), pool['output']) != (currency, ticker):
                raise ValueError(f'交易方向不匹配 {tx}')
            daily[day][0] += 1
            daily[day][1] += Decimal(paid)
            daily[day][2] += Decimal(received)
    if len(seen) != p['counts']['direct']:
        raise ValueError('回购记录不完整')
    return price_payments(ticker, currency, first, min(cutoff, through), guide,
                          months, daily, prices, offline)


def price_payments(ticker, currency, first, through, guide, months, daily, prices, offline=True):
    totals, proof, supplements, unpriced = [], [], [], []
    for day in dates(first, through):
        count, paid, received = daily.get(day, (0, 0, 0))
        price = prices.get(day, {}).get(currency)
        if count and not (type(price) in (float, int) and math.isfinite(price)
                          and 0 < price and (currency == 'weth' or price < 2)):
            if currency in ('weth', 'usdc'):
                unpriced.append([day,count,str(paid),str(received)])
                continue
            source = None
            try:
                source, price = supplemental_price(day,currency,offline)
            except (OSError, KeyError, ValueError, TypeError) as exc:
                print('稳定币报价待核', day, str(exc), file=sys.stderr)
            if not source:
                unpriced.append([day,count,str(paid),str(received)])
                continue
            supplements.append(source)
        usd = float(paid * Decimal(str(price))) if count else 0
        ts = int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())
        totals.append([ts, usd])
        proof.append([day, count, str(paid), str(received), price, usd])
    return {'name': ticker, 'currency': currency.upper(), 'guide': guide, 'months': months,
            'columns':['date_utc','trades','paid','tokens','usd_price','usd'],
            'proof':proof, 'unpriced':unpriced, 'supplements':supplements, 'totalDataChart':totals}


# Only whole UTC days inside the reviewed block span can have genuine zero trades.
# Extend these dates together with the underlying ledger, never with the wall clock.
WALLET_PATHS = {
    'COW': ('weth', '2025-07-23', '2026-12-20', cow_payments),
    'LINK': ('usdc', '2026-11-20', '2026-12-19', link_payments),
}


def wallet_daily(ticker, cutoff, offline=True):
    currency, first, through, read_ledger = WALLET_PATHS[ticker]
    ledger, daily, trades = read_ledger()
    quotes, prices = contract_prices(currency, first, through, offline)
    proof = price_payments(ticker, currency, first, min(cutoff, through),
                           ledger['response_path'], [], daily, prices, offline)
    proof.update(ledger=ledger, quotes=quotes, scan_start=first, scan_end=through)
    proof['trades'] = {d:trades[d] for d in sorted(trades) if first <= d <= min(cutoff, through)}
    return proof


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', action='store_true', help='仅用已保存响应重新计算')
    parser.add_argument('--quotes-only', action='store_true')
    args = parser.parse_args()
    quote, prices = price_history(args.offline)
    if args.quotes_only:
        print('报价', quote['retrieved_at'], quote['sha256'])
        return
    # Only consume a failed collector's cache if it wrote a new status for this run.
    if not args.offline:
        subprocess.run([sys.executable, str(ROOT/'scripts/catalog_market.py')], cwd=ROOT, check=True)
        previous = (OUT/'flows.json').stat().st_mtime_ns if (OUT/'flows.json').exists() else None
        rc = subprocess.run([sys.executable, str(ROOT/'scripts/catalog_flows.py')], cwd=ROOT).returncode
        if rc and (not (OUT/'flows.json').exists() or (OUT/'flows.json').stat().st_mtime_ns == previous):
            raise RuntimeError('缺少可核验的协议更新状态')
    subprocess.run([sys.executable, str(ROOT/'scripts/catalog_supply.py')], cwd=ROOT, check=True)
    errors = compile_catalog(quote, prices, args.offline)
    if errors:
        print(json.dumps(errors, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)


def sdex_burn_budget(raw):
    """Only the four non-Ethereum fee allocations. Require all five components."""
    others = ('BSC', 'Polygon', 'Base', 'Arbitrum')
    parent = dict(raw.get('totalDataChart', []))
    result = {}
    for ts, group in raw.get('totalDataChartBreakdown', []):
        if not isinstance(group, dict) or set(group) != {'Ethereum', *others}:
            continue
        if not all(isinstance(g, dict) and set(g) == {'SMARDEX AMM'} for g in group.values()):
            continue
        parts = {chain: g['SMARDEX AMM'] for chain, g in group.items()}
        if not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in parts.values()):
            continue
        # Five independently rounded cents and one rounded parent.
        if parent.get(ts) is None or abs(math.fsum(parts.values())-parent[ts]) > .030001:
            continue
        day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
        if day in result:
            raise ValueError('SDEX 重复日期')
        result[day] = math.fsum(parts[c] for c in others)
    return result


def compile_catalog(quote, prices, offline=True):
    dashboard = load(DATA / 'dashboard-lite.json')
    catalog = load(AMM / 'catalog.json')['projects']
    primary = {p['ticker'] for p in dashboard['projects']}
    cutoff = dashboard['completed_day_cutoff_utc']
    markets, flows, supply = [load(OUT / (name + '.json')) for name in ['markets','flows','supply']]
    projects = []
    for p in catalog:
        t = p['symbol']
        if t in primary:
            continue
        if t not in markets or t not in flows or t not in supply:
            if __package__:
                from .catalog_amm_gaps import pending_metrics
            else:
                from catalog_amm_gaps import pending_metrics
            projects.append(pending_metrics(p,cutoff,archive))
            continue
        mk, f, release = markets[t], flows[t], supply[t]
        sources = mk['sources'] + f['sources']
        for s in sources + release['sources']:
            check_source(s)
        scope = f['holders_scope']
        note = f['holders_note']
        label = {'buyback':'回购统计','allocation':'分配预算','reserve':'储备入账',
                 'mixed':'分项待拆','action':'需质押','unknown':'待核实'}[scope]
        if t in ('CLANKER', 'TREE', 'EDGE'):
            label = '钱包入账'
        series = {row['date']: [row['fees'], row['revenue'], row['holders'], row['holders'] if t in ('LINK','ORCA','SKY') else None] for row in f['history']
                  if row['date'] <= cutoff}
        # Neither staking rewards nor untraceable transfers are a dollar buyback.
        for values in series.values():
            if scope in ('mixed', 'action', 'unknown', 'reserve') or t == 'ORCA' or t in WALLET_PATHS or t in PATHS:
                values[2] = None
            if scope == 'reserve':
                values[1] = None
        if t == 'ORCA':
            label = 'xORCA 预算'
            note = '按手续费推算的预算用于 xORCA 质押奖励。另有团队回购计划，尚缺普通持币者对应的执行总额。'
            sources.append(dict(kind='allocation_rule',title='xORCA 与团队采购的分配规则',
                                url='https://forums.orca.so/t/tokenholder-proposal-resourcing-orca-for-its-next-phase/1281'))
        if t == 'FOR':
            label = '历史转账'
            note = '已收录的 15 笔销毁转账止于 2021-12-06，只记录转入数量，缺少逐笔购买支出。'
            sources.append(dict(kind='transfers', title='历史销毁转账', url='../research/buyback_expansion/for_burn_transfers.csv'))
            sources.append(dict(kind='allocation_rule',title='ForTube 治理池回购说明',
                                url='https://fortube.medium.com/fdao-faq-178af0869e05'))
        if t == 'KNC':
            label = '旧币销毁'
            note = '262 条销毁记录来自旧币 KNCL，止于 2021-06-22。现币 KNC 的治理奖励需要质押和投票。'
            sources.append(dict(kind='legacy', title='旧币交易记录', url='../research/buyback_expansion/knc_verified_trades.csv'))
            sources.append(dict(kind='migration',title='Kyber 官方换币说明',
                                url='https://docs.kyberswap.com/governance/knc-token'))
        if t == 'SDEX':
            label = '四链预算'
            note = '只加总 BSC、Polygon、Base 与 Arbitrum 四链的回购销毁预算。以太坊的质押池分配另列，分项缺失时留空。'
            src = next(s for s in f['sources'] if s['kind']=='holders')
            if src.get('response_path') and src['status'] != 'unsupported':
                for day, value in sdex_burn_budget(load(ROOT/'web'/src['response_path'])).items():
                    if day in series:
                        series[day][2] = value
        if t in WALLET_PATHS:
            proof = wallet_daily(t, cutoff, offline)
            scope, label = 'buyback', '钱包实付'
            if t == 'COW':
                note = ('按两个官方钱包实际支付的 WETH 和当日 UTC 零点附近的美元价换算。'
                        '买回的 COW 用于抵消求解器奖励发放，统计的是买入总额。')
            else:
                label = '储备实购'
                note = ('仅计以太坊上同笔付出 USDC、收到 LINK 并可追至储备的买入。'
                        '按成交日 UTC 零点附近的 USDC 美元价换算，剔除直接转入的 LINK。')
            inputs = [proof['ledger'], *proof['quotes']]
            if 'rpc_archive' in proof['ledger']:
                inputs.append(proof['ledger']['rpc_archive'])
            provider = '协议钱包结算'
        elif t in PATHS:
            proof = direct_daily(p, prices, cutoff, offline)
            inputs = [quote]
            provider = '池内成交汇总'
            quote_unit = proof['currency']
            label = '链上买入'
            note = (f"逐笔累加已核实的 {quote_unit} 支付额，按每日美元报价折算，缺价时核对 UTC 零点前后 1 小时内的合约报价。"
                    + ('只计买入 SKY 的部分，另付的质押奖励已剔除。' if t == 'SKY' else
                       '只计历史买入，不含另付的做市资金。'))
        if t in WALLET_PATHS or t in PATHS:
            raw = json.dumps(proof, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
            sources = [{**s, 'kind':'reported_holders'} if s['kind']=='holders' else s for s in sources]
            sources += [*inputs, *proof['supplements'], {'kind':'holders','url':proof['guide'],'provider':provider,
                                'status':'derived', 'first_observation': proof['proof'][0][0] if proof['proof'] else None,
                                'latest_observation': proof['proof'][-1][0] if proof['proof'] else None,
                                **({'refresh_error':'存在未定价的成交日'} if proof['unpriced'] else {}),
                                **archive('direct-'+t,raw)}]
            for day, _, _, _, _, usd in proof['proof']:
                series.setdefault(day, [None,None,None,None])[2] = usd
        rows = [[day,*values] for day,values in sorted(series.items())]
        history = archive('series-'+t, json.dumps({'ticker':t,'rows':rows},
                          separators=(',',':'),allow_nan=False).encode())
        windows = {}
        for n in (7,30,90,365):
            start = (date.fromisoformat(cutoff)-timedelta(days=n-1)).isoformat()
            window = {}
            for i,kind in enumerate(('fees','revenue','holders','comparison_only'),1):
                vs = [row[i] for row in rows if start<=row[0]<=cutoff and row[i] is not None]
                coverage = len(vs)
                total = math.fsum(vs) if vs else None
                window[kind] = dict(start=start,end=cutoff,days=n,complete=coverage==n,
                                    coverage_days=coverage,observed_usd=total,
                                    usd=total if coverage==n else None)
            windows[str(n)] = window
        projects.append(dict(ticker=t, name=p['name'], market=mk['market'], windows=windows,
                             capture=dict(stat_label=label, stat_note=note),
                             data_sources=sources, catalog_metrics=dict(series=history,
                                 market_note=mk['note'],revenue_note=f['note'],scope=scope,
                                 supply=release)))
    errors = {p['ticker']+'-'+s['kind']:s['refresh_error'] for p in projects
              for s in p['data_sources'] if s.get('refresh_error')}
    save(OUT / 'overview.json', dict(version=1, as_of=dashboard['as_of'], errors=errors,
        completed_day_cutoff_utc=cutoff,projects=projects))
    print('扩展项目',len(projects),'截止',cutoff)
    for p in projects:
        w = p['windows']['30']
        print(p['ticker'],p['market']['market_cap'],p['market']['fully_diluted_valuation'],
              w['revenue']['usd'],w['holders']['usd'],p['catalog_metrics']['supply']['tokens'])
    return errors


if __name__ == '__main__':
    main()
