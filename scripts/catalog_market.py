#!/usr/bin/env python3
"""Fetch USD quotes for the extra tokens in the local buyback catalog.

Pin each ID to a chain and contract. Keep the raw asset directory for rechecking
identity, but do not fetch a multi-MB directory on every quote refresh.
"""
import argparse
import datetime as dt
import hashlib
import http.client
import json
import math
import time
import urllib.error
import urllib.request

if __package__:
    from . import refresh
else:
    import refresh

OUT = refresh.ROOT / 'data' / 'catalog-metrics'
CATALOG = refresh.ROOT / 'data' / 'amm-buybacks' / 'catalog.json'
REGISTRY = 'https://api.coingecko.com/api/v3/coins/list?include_platform=true'
QUOTES = 'https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&ids='
FORTUBE = 'https://api.coinmarketcap.com/data-api/v3/cryptocurrency/detail?id=4118'

# CoinGecko platform names. CMC 4118 is ForTube, absent from active CG markets.
ASSETS = {
    'OLY': ('oly-2', 'ethereum', '0x114c7f70be175b1c5a1740eabb8d33bb6dc8b675'),
    'HYDRA': ('hydra-3', 'ethereum', '0xcc7ed2ab6c3396ddbc4316d2d7c1b59ff9d2091f'),
    'TORUS': ('torus-2', 'ethereum', '0xb47f575807fc5466285e1277ef8acfbb5c6686e8'),
    'HEDGE': ('hedgehood', 'robinhood', '0x3f9108a3beca998c14c6dda822a7e8eaeb88e20d'),
    'FWA': ('fake-world-assets', 'ethereum', '0xa0df17b5ac76ababa36e1450e2cbcd18a620c845'),
    'EKUBO': ('ekubo-protocol', 'ethereum', '0x04c46e830bb56ce22735d5d8fc9cb90309317d0f'),
    'AVNT': ('avantis', 'base', '0x696f9436b67233384889472cd7cd58a6fb5df4f1'),
    'MNDE': ('marinade', 'solana', 'MNDEFzGvMt87ueuHvVU9VcTqsAP5b3fTGPsHuuPA5ey'),
    'SKY': ('sky', 'ethereum', '0x56072c95faa701256059aa122697b133aded9279'),
    'CLANKER': ('tokenbot-2', 'base', '0x1bc0c42215582d5a085795f4badbac3ff36d1bcb'),
    'COW': ('cow-protocol', 'ethereum', '0xdef1ca1fb7fbcdc777520aa7f396b4e015f497ab'),
    'EDGE': ('edgex', 'ethereum', '0xb0076de78dc50581770bba1d211ddc0ad4f2a241'),
    'FLUID': ('instadapp', 'ethereum', '0x6f40d4a6237c257fff2db00fa0510deeecd303eb'),
    'FOR': ('4118', 'ethereum', '0x1fcdce58959f536621d76f5b7ffb955baa5a672f'),
    'GMX': ('gmx', 'arbitrum-one', '0xfc5a1a6eb076a2c7ad06ed22c90d7e710e35ad0a'),
    'JTO': ('jito-governance-token', 'solana', 'jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL'),
    'KNC': ('kyber-network-crystal', 'ethereum', '0xdefa4e8a7bcba345f687a2f1456f5edd9ce97202'),
    'LDO': ('lido-dao', 'ethereum', '0x5a98fcbea516cf06857215779fd812ca3bef1b32'),
    'LINK': ('chainlink', 'ethereum', '0x514910771af9ca656af840dff83e8264ecf986ca'),
    'MKR': ('maker', 'ethereum', '0x9f8f72aa9304c8b593d555f12ef6589cc3a579a2'),
    'ORCA': ('orca', 'solana', 'orcaEKTdK7LKz57vaAYr9QeNsVEPfiu6QeMU1kektZE'),
    'REZ': ('renzo', 'ethereum', '0x3b50805453023a91a8bf641e279401a0b23fa6f9'),
    'SDEX': ('smardex', 'ethereum', '0x5de8ab7e27f6e7a1fff3e5b337584aa43961beef'),
    'TREE': ('treehouse', 'ethereum', '0x77146784315ba81904d654466968e3a7c196d1f3'),
}
NOTES = {
    'SKY': 'SKY 与旧代币 MKR 分开计价。',
    'MKR': '旧版 MKR 单独计价，未并入 SKY。',
    'EDGE': '按以太坊合约核对 edgeX，排除同名代币。',
    'FOR': '按 ForTube 以太坊合约匹配 CoinMarketCap 报价。',
    'KNC': '行情采用迁移后的 KNC，旧合约销毁记录单独展示。',
}
FIELDS = ('current_price', 'market_cap', 'fully_diluted_valuation',
          'circulating_supply', 'total_supply', 'max_supply')


def utcnow():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def fetch(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'LocalTokenResearch/1.0'})
    for attempt in range(2):
        refresh.wait_for_vendor_slot(url)
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                raw = response.read()
            break
        except urllib.error.HTTPError as error:
            if attempt or error.code != 429:
                raise
            delay = refresh.retry_after_delay(error.headers.get('Retry-After'))
            refresh.defer_vendor_requests(url, delay)
            time.sleep(delay)
    retrieved = utcnow()
    data = json.loads(raw)
    if not data or (isinstance(data, dict) and 'error' in data):
        raise ValueError('未取得有效行情响应')
    sha = hashlib.sha256(raw).hexdigest()
    path = OUT / 'raw' / f'market-{sha}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_bytes() != raw:
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(raw)
        tmp.replace(path)
    return data, {'url': url, 'retrieved_at': retrieved, 'response_path': '../data/catalog-metrics/raw/' + path.name,
                  'sha256': sha, 'stored_sha256': sha, 'status': 'fresh'}


def archived(meta):
    sha = meta['sha256']
    path = OUT / 'raw' / f'market-{sha}.json'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError('历史行情存档校验失败')
    return json.loads(raw)


def identity_map(recheck):
    path = OUT / 'market-identity.json'
    meta = refresh.load(path)
    cached = meta and not recheck
    if cached:
        rows = archived(meta)
        meta = {**meta, 'status': 'cached'}
    else:
        rows, meta = fetch(REGISTRY)
    if not isinstance(rows, list):
        raise ValueError('行情目录响应异常')
    indexed = {r['id']: r for r in rows}
    # A partial response should not replace a good directory snapshot.
    if not cached and all(valid_identity(symbol, indexed.get(cid, {}))
                          for symbol, (cid, _, _) in ASSETS.items() if symbol != 'FOR'):
        refresh.dump(path, meta)
    return indexed, meta


def valid_identity(symbol, record):
    cid, chain, address = ASSETS[symbol]
    value = record.get('platforms', {}).get(chain)
    if chain != 'solana' and value:
        value = value.lower()
    return (record.get('id') == cid and record.get('symbol', '').upper() == symbol
            and value == address)


def fortube_row(data):
    cid, _, address = ASSETS['FOR']
    r = data['data']
    if (str(r['id']) != cid or r['symbol'] != 'FOR' or r['name'] != 'ForTube'
            or not any(p.get('contractChainId') == 1 and p.get('contractAddress', '').lower() == address
                       for p in r['platforms'])):
        raise ValueError('ForTube 合约与行情 ID 不符')
    stats = r['statistics']
    keys = ('price', 'marketCap', 'fullyDilutedMarketCap', 'circulatingSupply', 'totalSupply', 'maxSupply')
    return {**{k: stats.get(v) for k, v in zip(FIELDS, keys)}, 'last_updated': r['latestUpdateTime'],
            'id': cid, 'symbol': 'FOR', 'volume': stats.get('volume24h')}


def positive(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value > 0 else None


def quote(symbol, row, source):
    cid, platform, contract = ASSETS[symbol]
    if row.get('id') != cid or row.get('symbol', '').upper() != symbol:
        raise ValueError('缺少对应合约的行情')
    timestamp = dt.datetime.fromisoformat(row['last_updated'].replace('Z', '+00:00'))
    market = {field: positive(row.get(field)) for field in FIELDS}
    price, total = market['current_price'], market['total_supply']
    if not price or not total or not timestamp.tzinfo:
        raise ValueError('未取得可核实的价格、总量和报价时间')
    market.update(last_updated=row['last_updated'], remaining_supply_fdv=price * total,
                  original_cap_fdv=None, source='https://coinmarketcap.com/currencies/the-force-protocol/'
                  if symbol == 'FOR' else f'https://www.coingecko.com/en/coins/{cid}')
    info = {**source, 'kind': 'market', 'provider': 'CoinMarketCap' if symbol == 'FOR' else 'CoinGecko',
            'latest_observation': row['last_updated'], 'coin_id': cid, 'platform': platform, 'contract': contract}
    note = NOTES.get(symbol, '')
    if not market['market_cap'] or not market['circulating_supply']:
        market['market_cap'] = None
        note += '行情源未提供有效流通数据，流通市值留空。'
    if symbol == 'FOR' and row.get('volume') == 0:
        note += '该报价的 24 小时成交额为零，流动性有限。'
    return {'market': market, 'sources': [info], 'note': note}


def fallback(symbol, old, url, reason):
    meta = {'attempted_at': utcnow(), 'requested_url': url, 'refresh_error': reason}
    if old:
        try:
            previous = old['sources'][0]
            raw = archived(previous)
            row = (fortube_row(raw) if symbol == 'FOR' else
                   next(r for r in raw if r['id'] == ASSETS[symbol][0]))
            return quote(symbol, row, {**previous, **meta, 'status': 'cached'})
        except (OSError, ValueError, KeyError, IndexError, TypeError, StopIteration, AttributeError):
            pass
    return {'market': {}, 'sources': [{**meta, 'url': url, 'kind': 'market', 'status': 'missing'}],
            'note': '本轮未取得可核对的行情。'}


def refresh_markets(recheck=False):
    symbols = [p['symbol'] for p in refresh.load(CATALOG)['projects']
               if p['symbol'] not in refresh.PROJECTS and p['symbol'] in ASSETS]
    output = OUT / 'markets.json'
    old = refresh.load(output, {})
    result = {}
    for group in ([s for s in symbols if s != 'FOR'], [s for s in symbols if s == 'FOR']):
        if not group:
            continue
        cmc = group == ['FOR']
        url = FORTUBE if cmc else QUOTES + ','.join(ASSETS[s][0] for s in group)
        try:
            if not cmc:
                registry, registry_meta = identity_map(recheck)
            raw, meta = fetch(url)
            if cmc:
                rows = {'4118': fortube_row(raw)}
            else:
                rows = {r['id']: r for r in raw}
                meta['identity_source'] = registry_meta
        except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as error:
            for symbol in group:
                result[symbol] = fallback(symbol, old.get(symbol), url, str(error))
            continue
        for symbol in group:
            cid = ASSETS[symbol][0]
            try:
                if not cmc and not valid_identity(symbol, registry.get(cid, {})):
                    raise ValueError('代币合约与行情目录不符')
                result_row = quote(symbol, rows.get(cid, {}), meta)
                previous = old.get(symbol, {}).get('market', {}).get('last_updated')
                if previous and result_row['market']['last_updated'] < previous:
                    raise ValueError('行情时间早于上次报价')
                result[symbol] = result_row
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                result[symbol] = fallback(symbol, old.get(symbol), url, str(error))
    refresh.dump(output, result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-identities', action='store_true', help='重新拉取 CoinGecko 合约目录')
    args = parser.parse_args()
    markets = refresh_markets(args.verify_identities)
    for ticker, item in markets.items():
        m, src = item['market'], item['sources'][0]
        print(ticker, src['status'], m.get('market_cap'), m.get('remaining_supply_fdv'), src.get('refresh_error', ''))
