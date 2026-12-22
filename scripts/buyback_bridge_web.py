"""只读转换已有证据。运行时不联网，不写原始数据。

输入
  data/amm-checks/{jup-solana,pump-solana}
  research/buyback_bridge/{other,ray,uni_routes.csv}
  research/uni_timing/{releases.csv,core,raw}
  research/buyback_paths/runs/20261221T125921Z-01/paths/ray
  research/buyback_paths/runs/20261221T133240Z-03/paths/uni

一条链上交易只生成一个事件。只加总买到目标币的池端成交，不重复累计
中间币、入库、解包或销毁。价格是单笔交换前后边际价，每单位目标币
对应多少输入币。move 以百分数表示。缺少连续池状态的地方返回 None。
"""

import base64
import csv
import gzip
import hashlib
import json
import struct
from datetime import datetime, timezone
from decimal import Decimal as D, localcontext
from pathlib import Path


RAY_PATH = 'buyback_paths/runs/20261221T125921Z-01/paths/ray'
UNI_PATH = 'buyback_paths/runs/20261221T133240Z-03/paths/uni'
SOLSCAN = 'https://solscan.io/'
ETHERSCAN = 'https://etherscan.io/'
RAY_POOL = '2AXXcN6oN9bBT5owwmTH53C7QHUXvhLeu718Kqt8rvY2'
COLLECTOR = 'PNLCQcVCD26aC7ZWgRyr5ptfaR7bBrWdTFgRWwu2tvF'
RAY_ACCOUNT = 'HQizfg8T6SvFiMvRqbcxFi5mhUzAf5K57SSsyqwVVzvx'
RAY = '4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R'
WSOL = 'So11111111111111111111111111111111111111112'
SOL_TOKENS = {
    WSOL: 'WSOL',
    'cbbtcf3aa214zXHbiAZQwf4122FBYbraNdFqgw4iMij': 'cbBTC',
    '7vfCXTUXx5WJV5JADk17DUJ4ksgau7utNKj4b963voxs': 'WETH',
    '8sdE4z8X8DZNjFSXW6fJt66339xLGmBA9Q1h8zxMpXKt': 'UTHR',  # https://utherverse.io/
    'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v': 'USDC',
    'Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB': 'USDT',
    'mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So': 'mSOL',
}
# Raydium CLMM, AMM v4, CPMM 的指令参数位置不同。
POOL_INDEX = {
    'CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK': 2,
    '675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8': 1,
    'CPMMoo8L3F4NbTegBCKVNunggL7H1ZpdTHKxQB5qKP1C': 3,
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def rows(path):
    with path.open(encoding='utf-8-sig') as file:
        return list(csv.DictReader(file))


def read(path):
    with gzip.open(path, 'rt', encoding='utf-8') as file:
        return json.load(file)


def result(resp):
    if isinstance(resp, list):
        resp, = resp
    return resp['result']


def utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def quantity(raw, decimals):
    return format(D(raw) / 10**decimals, 'f')


def leg(pool, pos, token_in, token_out, paid, amount, prices=None, sol=False):
    a, b = prices or (None, None)
    if a is not None:
        check(a > 0 and b > 0, '池价必须为正')
    return dict(pool=pool, poolId='', poolUrl=(SOLSCAN+'account/' if sol else ETHERSCAN+'address/')+pool,
                pos=pos, input=token_in, output=token_out, paid=paid, amount=amount,
                before=float(a) if a is not None else None,
                after=float(b) if b is not None else None,
                move=float(100*(b/a-1)) if a is not None else None)


def event(ts, block, identifier, kind, label, legs, note, sol=False):
    check(legs and len({v['pos'] for v in legs}) == len(legs), '缺成交或同笔重复')
    units = {v['input'] for v in legs}
    pools = list(dict.fromkeys(v['pool'] for v in legs))
    return dict(time=ts, block=block, id=identifier,
                url=(SOLSCAN+'tx/'+identifier if sol else ETHERSCAN+'tx/'+identifier+'#eventlog'),
                kind=kind, label=label,
                paid=format(sum(D(v['paid']) for v in legs), 'f') if len(units)==1 else None,
                unit=legs[0]['input'] if len(units)==1 else '',
                amount=format(sum(D(v['amount']) for v in legs), 'f'),
                pool=pools[0] if len(pools)==1 else f'{len(pools)} 个池',
                note=note, legs=legs,
                **{k: legs[0][k] if len(legs)==1 else None for k in ('before','after','move')})


def sol_balances(t):
    keys = t['transaction']['message']['accountKeys']
    balances = {}
    for when in ('pre', 'post'):
        for row in t['meta'][when+'TokenBalances']:
            key = keys[row['accountIndex']]['pubkey']
            b = balances.setdefault(key, dict(mint=row['mint'], owner=row['owner'], pre=0, post=0))
            check((row['mint'], row['owner']) == (b['mint'], b['owner']), 'SPL 账户变化')
            b[when] = int(row['uiTokenAmount']['amount'])
    for b in balances.values():
        b['delta'] = b['post']-b['pre']
    return balances


def sol_transfer(ix):
    x = ix['parsed']
    check(x['type'] in ('transfer', 'transferChecked') and ix['program']=='spl-token', 'SPL 转账')
    q = x['info']
    n = q['amount'] if x['type']=='transfer' else q['tokenAmount']['amount']
    return q['source'], q['destination'], int(n)


def ray_sqrt(tx):
    # 2AXX 的 token0 为 WSOL，token1 为 RAY。Anchor 事件自第 169 字节起为 sqrt_price_x64。
    prefix = hashlib.sha256(b'event:SwapEvent').digest()[:8]
    n = 0
    for ch in RAY_POOL:
        n = n*58 + '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'.index(ch)
    prefix += n.to_bytes(32, 'big')
    data = [base64.b64decode(l.split()[-1]) for l in tx['meta']['logMessages'] if l.startswith('Program data: ')]
    raw, = [v for v in data if v.startswith(prefix)]
    check(len(raw) in (205, 221), 'CLMM 事件布局变化')
    return int.from_bytes(raw[169:185], 'little')


def ray_price(x):
    return (D(2**64) / x)**2 / 1000


def ray_prices(folder):
    """只连接已完整复核的连续池记录，或同一 slot 相邻交易。"""
    windows = {r['month']: r for r in rows(folder/'pool_windows.csv')}
    previous = {}
    prices = {}
    for r in rows(folder/'pool_events.csv'):
        m = r['month']
        check(windows[m]['pool']==RAY_POOL and int(windows[m]['unresolved'])==0, '主池短窗缺数据')
        if not r['sqrt_after']:
            if r['kind'] not in ('失败', '仅提及池子'):
                previous.pop(m, None)
            continue
        end = ray_price(int(r['sqrt_after']))
        if m in previous and r['attributed']=='1':
            prices[r['signature']] = (previous[m], end)
        previous[m] = end
    return prices


def ray_trade(tx, pool, token, decimals, prices, pairs, recorded=None):
    msg = tx['transaction']['message']
    h = tx['transaction']['signatures'][0]
    check(tx['meta']['err'] is None and any(k['signer'] and k['pubkey']==COLLECTOR
          for k in msg['accountKeys']), 'RAY 收集人签名')
    group, = [g for g in tx['meta']['innerInstructions']
              if any(i['programId'] in POOL_INDEX for i in g['instructions'])]
    inner = group['instructions']
    swaps = [j for j,v in enumerate(inner) if v['programId'] in POOL_INDEX]
    j = swaps[-1]
    ix = inner[j]
    check(ix['accounts'][POOL_INDEX[ix['programId']]]==pool, '末跳池不符')
    # 在池调用下逐笔核对输入、池金库输出、最终收款人净变动。
    transfers = [(i, sol_transfer(x)) for i,x in enumerate(inner) if i>j
                 and x.get('parsed',{}).get('type') in ('transfer','transferChecked')]
    (i1, (_, vault_in, a)), (i2, (vault_out, dst, b)) = transfers
    check(i1==j+1 and i2==j+2 and ix['stackHeight']==2
          and inner[i1]['stackHeight']==inner[i2]['stackHeight']==3
          and inner[i1]['parsed']['info']['authority']==COLLECTOR,'PNLC 支付权限/内部调用祖先')
    a0 = ix['accounts']
    offsets = {1:(4,5),2:(5,6),3:(6,7)}[POOL_INDEX[ix['programId']]]
    check({a0[jj] for jj in offsets}=={vault_in,vault_out}
          and pairs[pool][0]==ix['programId'],'Raydium 金库与实际程序不符')
    bal = sol_balances(tx)
    check(bal[vault_in]['mint']==token and bal[vault_in]['delta']==a
          and bal[vault_out]['mint']==RAY and bal[vault_out]['delta']==-b
          and dst==RAY_ACCOUNT and bal[dst]['owner']==COLLECTOR and bal[dst]['delta']==b, 'RAY 收支')
    if recorded:
        keys = ['slot','outer','last_cpi_index','last_payment_index','ray_transfer_index',
                'last_input_raw','received_ray_raw','hops']
        check([int(recorded[k]) for k in keys]==[tx['slot'],group['index'],j,i1,i2,a,b,len(swaps)]
              and h==recorded['signature'] and recorded['utc']==utc(tx['blockTime']), 'RAY 明细冲突')
    if prices:
        check(pool==RAY_POOL and prices[1]==ray_price(ray_sqrt(tx)), 'RAY 价格记录')
    unit = SOL_TOKENS.get(token, token[:8]+'…')
    position = f"指令 {group['index']} · 内部 {j} · 转账 {i1}/{i2}"
    item = leg(pool,position,unit,'RAY',quantity(a,decimals),quantity(b,6),prices,sol=True)
    item.update(vaults=[vault_in,vault_out], program=ix['programId'])
    note = ('多跳，只计买入 RAY 的最后一跳。' if len(swaps)>1 else '单跳，池金库流出与收集人到账一致。')
    if prices:
        note += '价格取同池相邻 Swap 的 sqrtPriceX64，换算为 WSOL/RAY。'
    if token not in SOL_TOKENS:
        note += '付款币铸币地址 '+token+'，未核简称。'
    return event(utc(tx['blockTime']),tx['slot'],h,'direct','收集人买入 RAY',[item],note,sol=True)


def ray(research):
    pairs = pair_data(research.parent)
    folder = research/RAY_PATH
    prices = ray_prices(folder)
    events = []
    prior = {}
    for r in rows(folder/'ledger.csv'):
        if r['kind']!='直接买入':
            continue
        h = r['signature']
        tx = read(folder/'raw'/('tx_'+h+'.json.gz'))['response']['result']
        if r['last_pool']==RAY_POOL:
            k = int(r['slot']), int(r['index'])
            after = ray_price(ray_sqrt(tx))
            prev = prior.get((k[0],k[1]-1))
            if prev:
                prices[h] = (prev, after)
            prior[k] = after
        events.append(ray_trade(tx,r['last_pool'],r['last_mint'],int(r['last_decimals']),prices.get(h),pairs,r))
    check(len(events)==328 and sum(D(v['amount']) for v in events)==D('6307.479154'), '首批 RAY')
    # 原桥接研究另有三笔 12 月 21 日买入。同一池倒序分页给出前笔，不用三笔累计变化。
    raw = read(research/'buyback_bridge/ray/transactions.json.gz')
    txs = [r['response']['result'] for r in raw['transactions']]
    hashes = [t['transaction']['signatures'][0] for t in txs]
    cursor = raw['pool']['request']['params']
    hist = raw['pool']['response']['result']
    check(cursor[0]==RAY_POOL and cursor[1]['before']==hashes[3]
          and [x['signature'] for x in hist]==hashes[:3][::-1], '原三次成交不连续')
    for x,y in zip(txs[:3],txs[1:4]):
        prices2 = ray_price(ray_sqrt(x)), ray_price(ray_sqrt(y))
        events.append(ray_trade(y,RAY_POOL,WSOL,9,prices2,pairs))
    check(sum(D(v['amount']) for v in events[-3:])==D('20.791891'), '12 月 21 日 RAY')
    return dict(symbol='RAY',name='Raydium',chain='Solana',kind='direct',
                rule='AMM v4 手续费的 12% 用于回购。收集人签字且成交到账才计入，直接领到的 RAY 和入库另记。',
                path='AMM v4 收集人 PNLC → 路由选池 → RAY 到账',
                destination='归集到协议持有账户，未认定销毁。',
                scope='2026 年 4、8、12 月 20 日各三个入库周期，另加 12 月 21 日三笔。4 月为事后归因。仅末跳计量，池价限能核对相邻交换的样本。',
                source='../research/'+RAY_PATH+'/README.md',events=events,changes=[])


UNI = '0x1f9840a85d5af5bf1d1762f925bdaddc4201f984'
FIRE = '0x0d5cd355e2abeb8fb1552f56c965b867346d6721'
DEAD = '0x'+'0'*36+'dead'
WETH = '0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'
HOT = '0xfaa318479b7755b2dbfdd34dc306cb28b420ad12'
SECOND = '0x1d42064fc4beb5f8aaf85f4617ae8b3b5b8bd801'
WRAPPED = '0x8626be23f128f5985a5d76359b10bf3db84a7306'
FWIN = '0xa250cc729bb3323e7933022a67b52200fe354767'
FWOUT = '0xe8e1f50392bd61d0f8f48e8e7af51d3b8a52090a'
SWAP3 = '0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67'
SWAP2 = '0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822'
MOVE = '0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'
RELEASE = '0x0143172ff1dd87f3691e870b3fb5616db820278d26d2d16c3e03330a240a6c38'
QUOTE = {
    WETH: ('WETH',18),
    '0x514910771af9ca656af840dff83e8264ecf986ca': ('LINK',18),
    '0x7fc66500c84a76ad7e9c93437bfc5ac33e2ddae9': ('AAVE',18),
    '0xdac17f958d2ee523a2206206994597c13d831ec7': ('USDT',6),
    '0x2260fac5e5542a773aa44fbcfedf7c193bc2c599': ('WBTC',8),
    '0x6b175474e89094c44da98b954eedeac495271d0f': ('DAI',18),
    '0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48': ('USDC',6),
}


def topic(l):
    return (l['topics'] or [''])[0]


def index(l):
    return int(l['logIndex'],16)


def addr(x):
    return '0x'+x[-40:]


def words(l):
    data = bytes.fromhex(l['data'][2:])
    return [int.from_bytes(data[i:i+32], 'big') for i in range(0,len(data),32)]


def signed(n):
    return n - 2**256 if n >= 2**255 else n


def v3_history(paths,pool):
    # Continuity must be established by complete, non-overlapping log pages.
    pages = {}
    for path in paths:
        o = read(path)
        q = o['query']
        if isinstance(q,list):
            q, = q
        p = q['params'][0]
        check(q['method']=='eth_getLogs' and p['address']==pool and p['topics']==[SWAP3], '池索引查询')
        lo, hi = int(p['fromBlock'],16), int(p['toBlock'],16)
        check(lo not in pages, '重复页')
        pages[lo] = hi, result(o['response'])
    previous = end = None
    prices = {}
    for lo,(hi,logs) in sorted(pages.items()):
        check(end is None or lo==end+1, '池索引不连续')
        end = hi
        last = None
        for l in logs:
            key = int(l['blockNumber'],16), index(l)
            check(lo<=key[0]<=hi and not l['removed'] and l['address']==pool and topic(l)==SWAP3
                  and (last is None or last<key), '池成交乱序')
            last = key
            sqrt = words(l)[2]
            if previous is not None:
                prices[(l['transactionHash'],index(l))] = previous, sqrt
            previous = sqrt
    return prices


def transfer(log, token, src, dst, n):
    return (log['address']==token and topic(log)==MOVE and addr(log['topics'][1])==src
            and addr(log['topics'][2])==dst and int(log['data'],16)==n)


def uni_v2(logs,i,payer,history):
    """Swap 前的 Sync 是该笔更新后的储备。还原更新前的储备，两边各取比价。"""
    l = logs[i]
    pool = l['address']
    is_wrap = pool==WRAPPED
    a,b,c,d = words(l)
    pay, receive = (a,d) if is_wrap else (b,c)
    src = addr(l['topics'][2])
    if min(pay,receive)<=0 or (b+c if is_wrap else a+d) or (not is_wrap and src!=payer):
        return None
    token0, token1 = (FWIN,FWOUT) if is_wrap else (WETH,UNI)
    has_input = any(transfer(t,token0,src,pool,pay) for t in logs[:i])
    has_output = any(transfer(t,token1,pool,src,receive) for t in logs[:i])
    if not has_input or not has_output:
        return None
    if is_wrap:
        unwrap = [index(t) for t in logs[i+1:] if transfer(t,UNI,FWOUT,src,receive)]
        if len(unwrap)!=1 or not any(transfer(t,FWOUT,src,'0x'+'0'*40,receive)
                                     and index(t)<unwrap[0] for t in logs[i+1:]):
            return None
        if src!=payer and not any(transfer(t,UNI,src,payer,receive) and index(t)>unwrap[0] for t in logs[i+1:]):
            return None
    if history is not None:
        check((l['transactionHash'],index(l)) in history, '第三批 V2 池来源冲突')
    prices = None
    sync = logs[i-1]
    if i and sync['address']==pool and topic(sync)=='0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1':
        x,y = words(sync)
        # token0/1 是 fwWETH/fwUNI 或 UNI/WETH。
        r,q = (x,y) if is_wrap else (y,x)
        if r>pay and q>0:
            prices = D(r-pay)/(q+receive), D(r)/q
    return leg(pool, f'日志 {index(l)}', 'fwWETH' if is_wrap else 'WETH',
               'fwUNI' if is_wrap else 'UNI',quantity(pay,18),quantity(receive,18),prices)


def uni(research):
    folder = research/UNI_PATH
    timing = research/'uni_timing'
    core, more = timing/'core', timing/'raw'
    main_pages = [*core.glob('part_*.gz'), *(p for p in core.glob('hot_*.gz') if p.name!='hot_26647605.json.gz'),
                  *more.glob('extrapool_*.gz')]
    prices = v3_history(main_pages,HOT)
    prices.update(v3_history(more.glob('second_*.gz'),SECOND))
    tokens = {r['pool']:r['token1'] for r in rows(research/'buyback_bridge/uni_routes.csv')}
    for pool, token in tokens.items():
        lookup = read(core/('pool_'+pool+'.json.gz'))['response']
        pair = [addr(v['result']) for v in sorted(lookup,key=lambda v:v['id'])[:2]]
        check(pair==[UNI,token], 'UNI 币序')
    verified = {(r['tx'],int(r['swap_log'])) for name in ('v3','v2') for r in rows(folder/(name+'.csv'))}
    verified.update((r['tx'],int(r['pair_swap'])) for r in rows(folder/'wrapped.csv'))
    seen = set()
    events = []
    for row in rows(timing/'releases.csv'):
        n, h, block = int(row['release_id']), row['tx'], int(row['block'])
        payer, burn = row['executor'], int(row['burn_log'])
        traced = 1740<=n<=1767
        path = core/('tx_'+h+'.json.gz') if traced else more/('receipt_'+h+'.json.gz')
        tx = result(read(path)['response'])
        logs = tx['logs']
        check(tx['transactionHash']==h and tx['status']=='0x1' and block==int(tx['blockNumber'],16)
              and utc(int(logs[0]['blockTimestamp'],16))==row['utc'], 'UNI 回执')
        check(any(transfer(t,UNI,payer,DEAD,int(D(row['amount'])*10**18)) and index(t)==burn for t in logs)
              and any(t['address']==FIRE and topic(t)==RELEASE and int(t['topics'][1],16)==n
                      and index(t)>burn for t in logs), 'UNI 兑换')
        before = [l for l in logs if index(l)<burn]
        last_in_tx = {}
        used = set()
        legs = []
        main_sold = sum(signed(words(l)[0]) for l in logs if l['address']==HOT and topic(l)==SWAP3
                        and signed(words(l)[0])>0)
        for i,l in enumerate(before):
            pool = l['address']
            key = h,index(l)
            if topic(l)==SWAP2:
                piece = uni_v2(before,i,payer,verified if traced else None)
                if piece:
                    legs.append(piece)
                    seen.add(key)
                continue
            if topic(l)!=SWAP3 or pool not in tokens:
                continue
            a,b,sqrt = words(l)[:3]
            x, y = signed(a),signed(b)
            prev = last_in_tx.get(pool)
            last_in_tx[pool] = sqrt
            if x>=0 or y<=0 or addr(l['topics'][2])!=payer:
                continue
            candidates = [index(t) for t in before[:i] if transfer(t,UNI,pool,payer,-x)]
            if len(candidates)!=1 or candidates[0] in used:
                continue
            inputs = [t for t in before[:i] if t['address']==tokens[pool] and topic(t)==MOVE
                      and addr(t['topics'][2])==pool and int(t['data'],16)==y]
            check(len(inputs)==1 and index(inputs[0]) not in used, 'V3 输入转账不唯一')
            used.add(index(inputs[0]))
            if traced:
                check(key in verified, '第三批 V3 池来源冲突')
            used.add(candidates[0])
            seen.add(key)
            unit, decimals = QUOTE[tokens[pool]]
            if key in prices:
                old, end = prices[key]
                check(end==sqrt and prev in (None,old), 'V3 直接前价')
                prev = old
            price = None
            if prev:
                scale = D(10)**(18-decimals)/2**192
                price = (D(prev)**2*scale,D(sqrt)**2*scale)
            legs.append(leg(pool,f'日志 {index(l)}',unit,'UNI',quantity(y,decimals),quantity(-x,18),price))
        if not legs:
            continue
        note = f"兑换 {n}。仅计能从池追到付款人的关联买入，交给 dead 的数量另记。"
        if main_sold:
            note += f"主池同笔另卖回 {quantity(main_sold,18)} UNI。"
        if any(v['output']=='fwUNI' for v in legs):
            note += 'fwUNI 等量解包后交付，按 UNI 计一次。'
        if n==1742:
            note += '买入在包装币池，主池只有卖出。'
        if not traced:
            note += '扩展样本按回执核对，未取得完整调用树。'
        events.append(event(row['utc'],block,h,'linked','第三方关联买入',legs,note))
    check(verified<=seen,'调用树核过的成交遗漏')
    return dict(symbol='UNI',name='Uniswap',chain='Ethereum',kind='linked',
                rule='外部执行者交 UNI 换取累积手续费资产。可使用库存，也能临时购币，协议未固定采购池。',
                path='已核实的交易池 → 付款人直接收币或解包收币 → Firepit 兑换',
                destination='付款人向 dead 交币。图表只计可核对的池内买入，按成交毛额记录，不抵扣同笔卖回。',
                scope='2026 年 12 月 6–21 日的 62 次兑换回执，其中 1740–1767 另核调用树。V3 依相邻 Swap，V2 依本笔 Sync 还原边际价。管理器转入未分配到具体池者不计。',
                source='../research/'+UNI_PATH+'/README.md',events=events,changes=[])


PUMP = 'pumpCmXqMfrsAkQ5r49WcJnRayYRqmXz6ae8H7H9Dfn'
PUMP_WALLETS = ['2ifjKjqtETDeHXKsrRxeKWUuwUtXxNS4HepT6eftj6Qz', '78hoB7emUo7zF5kdNf9TFxzpLRKCy8Jgft5cu69Byuax']
JUP = 'JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN'
LITTERBOX = '6tZT9AUcQn4iHMH79YZEXSy55kDLQ4VbA3PMtfLVNsFX'
SCORCH = 'SCoRcH8c2dpjvcJD6FiPbCSQyQgu3PcUAWj2Xxx3mqn'
SHARED = 'EHcege7dok1iYs7SxL2XzDPvhg6XzMVcx2V5SkMUurJP'


def actor(label, address, sol=True):
    return dict(label=label,address=address,url=(SOLSCAN+'account/' if sol else ETHERSCAN+'address/')+address)


WHIRL = 'whirLbMiicVdio4qvUfM5KAg6Ct8VwpYzGff3uctyCc'
VENUES = {
    SCORCH: 'Scorch',
    WHIRL: 'Orca Whirlpool',
    'CAMMCzo5YL8w4VFF8KVHrK22GGUsp5VTaW7grrKgrWqK': 'Raydium CLMM',
    'LBUZKhRxPF3XUpBCjp4YzTKgLccjZhTSDM9YuVaPwxo': 'Meteora DLMM',
    'HpNfyc2Saw7RKkQd8nEL4khUcuPhQ7WwY1B2qjx8jxFq': 'PancakeSwap',
    'goonuddtQRrWqqn5nFyczVKaie28f3kDkHWkHtURSLE': 'GoonFi',
}


def whirl_prices(tx, pool, decimals, paid, received):
    # https://github.com/orca-so/whirlpools/blob/main/programs/whirlpool/src/events.rs#L46-L58
    n = 0
    for ch in pool:
        n = n*58 + '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'.index(ch)
    prefix = hashlib.sha256(b'event:Traded').digest()[:8] + n.to_bytes(32, 'big')
    logs = [base64.b64decode(l.split()[-1]) for l in tx['meta']['logMessages'] if l.startswith('Program data: ')]
    decoded = [v for v in logs if len(v)==121 and v.startswith(prefix)
               and struct.unpack('<QQQQ',v[73:105])==(paid,received,0,0)]
    if len(decoded)!=1:
        return None
    data = decoded[0]
    def price(x):
        ratio = (D(int.from_bytes(x,'little')) / 2**64)**2
        return (1/ratio if data[40] else ratio)*D(10)**(6-decimals)
    return price(data[41:57]), price(data[57:73])


def base58key(text):
    n = 0
    for ch in text:
        n = n*58 + '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'.index(ch)
    return n.to_bytes(32,'big')


def pair_data(root):
    pairs = {}
    for filename in ['vaults.json.gz', 'extra.json.gz']:
        doc = read(root/'data/amm-checks/jup-solana'/filename)
        addresses = doc['query']['params'][0]
        pairs.update({k:(v['owner'],base64.b64decode(v['data'][0])) for k,v in
                      zip(addresses,doc['response']['result']['value']) if v})
    return pairs


def actual_pool(pair_map,swap,inner,k,pool,vin,vout,token,target):
    """Check per-program account slots. Scorch has a separate pair state, not a reserve pair AMM."""
    a = swap['accounts']
    program = swap['programId']
    venue = VENUES[program]
    if venue=='Scorch':
        check(pool==SHARED and a[0]==SHARED and a[4:8]==[vin,vout,token,target],'Scorch 交易账户')
        price_call = inner[k+1]
        pair = a[15]
        owner, data = pair_map[pair]
        check(owner==price_call['programId']==a[11]=='ojh19ojaKduoJZuaJADhcVGp4xt1TcdAvZmpVsCorch'
              and price_call['accounts'][6]==pair and price_call['accounts'][:3]==[SHARED,vin,vout]
              and len(data)==658,'Scorch 交易对记录')
        slots = (16,48,82,114)
    elif venue=='GoonFi':
        pair = a[1]
        owner, data = pair_map[pair]
        check(owner==program and pair==pool and a[4:8]==[vout,vin,target,token]
              and len(data)==2048,'GoonFi 交易对记录')
        slots = (80,144,112,176)
    else:
        layouts = {
            'Meteora DLMM':(0,2,3),
            'PancakeSwap':(2,5,6),
            'Raydium CLMM':(2,5,6),
            'Orca Whirlpool':(2,4,6) if len(a)==11 else (4,8,10),
        }
        x,y,z = layouts[venue]
        check(a[x]==pool and {a[y],a[z]}=={vin,vout}, '池/金库参数位置')
        check(pair_map[pool][0]==program,'末跳池状态账户归属')
        return pool
    m0,b0,m1,b1 = [data[j:j+32] for j in slots]
    check({(m0,b0),(m1,b1)}=={(base58key(token),base58key(vin)),(base58key(target),base58key(vout))},
          '交易对状态与金库冲突')
    return pair


def route_legs(tx,symbol,mint,recipient,pair_map):
    """Require opposing token movements in two vaults owned by the same on-chain account.
    Shared Scorch liquidity is reported via the independent pair state account. Never use
    the common Jupiter routing program or a token mint as a pool address.
    """
    h = tx['transaction']['signatures'][0]
    bal = sol_balances(tx)
    accounts = {a for a,v in bal.items() if v['owner']==recipient and v['mint']==mint}
    net = sum(bal[a]['delta'] for a in accounts)
    if net<=0:
        return []
    legs = []
    for g in tx['meta']['innerInstructions'] or []:
        ins = g['instructions']
        for j in range(2,len(ins)):
            if not all(x.get('parsed',{}).get('type') in ('transfer','transferChecked')
                       for x in ins[j-1:j+1]):
                continue
            _, vault_in, a = sol_transfer(ins[j-1])
            vault_out, user, b = sol_transfer(ins[j])
            v, w = bal.get(vault_in), bal.get(vault_out)
            if not v or not w or v['mint'] not in SOL_TOKENS or w['mint']!=mint:
                continue
            pool = v['owner']
            if pool!=w['owner'] or v['delta']!=a or w['delta']!=-b:
                continue
            # For a router custody account require a zero net balance and actual delivery.
            if user not in accounts:
                if user not in bal or bal[user]['delta']!=0:
                    continue
                forwarded = [sol_transfer(x) for x in ins[j+1:]
                             if x.get('parsed',{}).get('type') in ('transfer','transferChecked')]
                if not any(u==user and dst in accounts and qty==net for u,dst,qty in forwarded):
                    continue
            # Traverse the call stack, not just the nearest instruction naming these accounts.
            parent_height = ins[j]['stackHeight']-1
            if ins[j-1]['stackHeight']!=parent_height+1:
                continue
            k = next((q for q in range(j-2,-1,-1) if ins[q]['stackHeight']<=parent_height),None)
            if k is None:
                continue
            swap = ins[k]
            if swap['stackHeight']!=parent_height or swap['programId'] not in VENUES:
                continue
            pool = actual_pool(pair_map,swap,ins,k,pool,vault_in,vault_out,v['mint'],mint)
            decimals = 9 if v['mint']==WSOL else 8 if SOL_TOKENS[v['mint']] in ('WETH','cbBTC') else 6
            venue = VENUES[swap['programId']]
            prices = whirl_prices(tx,pool,decimals,a,b) if swap['programId']==WHIRL else None
            item = leg(pool,f"{venue} · 指令 {g['index']} · 内部 {k} · 转账 {j-1}/{j}",
                       SOL_TOKENS[v['mint']],symbol,quantity(a,decimals),quantity(b,6),prices,sol=True)
            item.update(vaults=[vault_in,vault_out],program=swap['programId'])
            legs.append(item)
    # Avoid incomplete attribution for a split order or unrelated movements in one signature.
    if not legs or sum(D(v['amount']) for v in legs)*10**6!=net:
        return []
    check(tx['meta']['err'] is None and h, '失败交易')
    return legs


def pump(root):
    pairs = pair_data(root)
    folder = root/'data/amm-checks/pump-solana'
    events = []
    original = read(root/'research/buyback_bridge/other/raw/pump_buy.json.gz')['response']['result']
    sample = original['transaction']['signatures'][0]
    check(original['transaction']['message']['instructions'][3]['programId']==read_idl(folder),
          '原 PUMP 样本非已知 RFQ')
    for i,wallet in enumerate(PUMP_WALLETS):
        page = read(folder/f'recent{i}.json.gz')
        check(page['query']['params'][0]==wallet, 'PUMP 地址')
        for entry in page['response']['result'][:18]:
            if entry['err']:
                continue
            h = entry['signature']
            tx = read(folder/('tx_'+h+'.json.gz'))['response']['result']
            check(tx['transaction']['signatures'][0]==h and tx['slot']==entry['slot']
                  and tx['blockTime']==entry['blockTime'] and tx['meta']['err'] is None, 'PUMP 回执')
            msg = tx['transaction']['message']
            if not any(k['pubkey']==wallet and k['signer'] for k in msg['accountKeys']):
                continue
            if not any(x['programId'].startswith('JUP6Lkb') for x in msg['instructions']):
                continue
            legs = route_legs(tx,'PUMP',PUMP,wallet,pairs)
            if not legs:
                continue
            note = '候选钱包 '+wallet[:8]+'… 签字，末跳流出与到账对平。'
            if any(l['program']==SCORCH for l in legs):
                note += 'Scorch 使用共享金库，以币对和内部转账位置区分。'
            events.append(event(utc(tx['blockTime']),tx['slot'],h,'linked','关联账户买入',legs,note,True))
    return dict(symbol='PUMP',name='pump.fun',chain='Solana',kind='linked',
                rule='据 DefiLlama 公开地址表，两个候选钱包通过 Jupiter 买入 PUMP。按签名和实际池端收支追踪，销毁不另计买入。',
                path='回购关联钱包 → Jupiter 路由 → 一个或多个池 → 同一钱包到账',
                destination='PUMP 进入关联钱包。尚未逐笔对应后续销毁。',
                scope='2026 年 12 月 21 日两地址各取最近 18 条活动。地址归属待官方独立确认。仅纳入池金库和净到账完全相符的买入。Orca 价格取同笔 Traded 事件。11 月 4 日旧例为订单引擎询价成交，未调用 AMM，已排除。',
                source='../data/amm-checks/pump-solana/README.md',
                actors=[actor('关联买方 '+str(k+1),a) for k,a in enumerate(PUMP_WALLETS)],
                example=SOLSCAN+'tx/'+sample,exampleId=sample,events=sorted(events,key=lambda v:v['time']),changes=[])


def read_idl(folder):
    with (folder/'rfq.json').open(encoding='utf-8') as file:
        return json.load(file)['address']


def jup(research):
    pairs = pair_data(research.parent)
    tx = read(research/'buyback_bridge/other/raw/jup_buy.json.gz')['response']['result']
    h = tx['transaction']['signatures'][0]
    legs = route_legs(tx,'JUP',JUP,LITTERBOX,pairs)
    check(len(legs)==1 and legs[0]['program']==SCORCH and D(legs[0]['amount'])==D('514.49256')
          and D(legs[0]['paid'])==D('1.690226223'),'JUP 最后一跳')
    unlinked = read(research/'buyback_bridge/other/raw/jup_in.json.gz')['response']['result']
    check(not route_legs(unlinked,'JUP',JUP,LITTERBOX,pairs),'JUP 转账误计')
    ev = event(utc(tx['blockTime']),tx['slot'],h,'linked','关联购入并转交',legs,
               'Scorch 共享金库。内部指令 12、13 对应两侧转账，15 将 JUP 转入 Litterbox。',True)
    events = [ev]
    folder = research.parent/'data/amm-checks/jup-solana'
    recent = read(folder/'recent.json.gz')
    account = 'DpVH8xQZ4aapxwZ6KW9nuEUs9zEePa8HQvXny9Ajj93T'
    check(recent['query']['params'][0]==account, 'Litterbox token account')
    seen = {h,unlinked['transaction']['signatures'][0]}
    for entry in recent['response']['result'][:50]:
        sig = entry['signature']
        if sig in seen:
            continue
        seen.add(sig)
        doc = read(folder/('tx_'+sig+'.json.gz'))
        t = doc['response']['result']
        check(entry['err'] is None and t['meta']['err'] is None and t['slot']==entry['slot']
              and t['blockTime']==entry['blockTime'] and t['transaction']['signatures'][0]==sig,
              'Litterbox 交易索引不符')
        bal = sol_balances(t)[account]
        check(bal['owner']==LITTERBOX and bal['mint']==JUP, 'Litterbox 身份')
        legs = route_legs(t,'JUP',JUP,LITTERBOX,pairs)
        if not legs:
            top = t['transaction']['message']['instructions']
            check(len(top)==1 and top[0]['parsed']['type']=='transfer' and not t['meta']['innerInstructions'],
                  '未知的 JUP 交易')
            continue
        check(sum(D(v['amount']) for v in legs)*10**6==bal['delta'], 'JUP 收款金额')
        note = '池金库净流出与 Litterbox 实收一致。'
        if any(l['move'] is not None for l in legs):
            note += '取同次 Orca Traded 事件的前后边际价。'
        events.append(event(utc(t['blockTime']),t['slot'],sig,'linked','关联购入并转交',legs,note,True))
    check(len(seen)==50 and len(events)==33,'JUP 样本覆盖')
    return dict(symbol='JUP',name='Jupiter',chain='Solana',kind='linked',
                rule='以 Litterbox 为收款端，从到账倒查同一交易的实际兑换。',
                path='Jupiter 路由 → Orca、Raydium、Meteora 或 Scorch → Litterbox',
                destination='经中转账户交付 JUP。未核实上游资金身份及买后销毁。',
                scope='2026 年 12 月 21 日 10:15–14:00 UTC，50 笔中 33 笔可核实末跳买入，剔除 17 笔纯转账。仅 Orca 的同笔事件有前后价格。',
                source='../data/amm-checks/jup-solana/README.md',actors=[actor('收款人',LITTERBOX), actor('收款代币账户',account)],
                example=ev['url'],exampleId=h,events=sorted(events,key=lambda v:v['time']),changes=[])


def projects(root: Path) -> list[dict]:
    """Return only real on-chain pool buys. Other product evidence stays in metadata."""
    research = root/'research'
    with localcontext() as ctx:
        ctx.prec = 68
        uni_data, ray_data = uni(research), ray(research)
        ray_data['actors'] = [actor('收集人',COLLECTOR),actor('RAY 收款账户',RAY_ACCOUNT)]
        uni_data['actors'] = [actor('Firepit',FIRE,False),actor('UNI/WETH 主池',HOT,False)]
        output = [uni_data,ray_data,pump(root),jup(research)]
    for s,n,c,k,r,p,d,x in [
        ('HYPE','Hyperliquid','HyperCore','book','手续费进入援助基金，基金在原生现货订单簿买入 HYPE。',
         '援助基金 → HYPE/USDC 订单簿','基金持有的 HYPE 按协议口径退出供应。','链上订单簿成交没有 AMM 池，排除。'),
        ('ASTER','Aster','BNB Smart Chain','index','公开成交索引与储备销毁分别登记。',
         '官方买入索引及独立储备销毁','不把储备销毁对应到某笔采购。','索引无成交交易哈希，储备销毁缺少同笔池成交。'),
        ('CAKE','PancakeSwap','BNB Smart Chain','disclosure','手续费处置取决于产品及政策时期。',
         '公开披露回购、铸造与销毁','具体买入去向未核实。','仅凭月度报告无法确定买入交易池。'),
        ('BNB','BNB Chain','BNB Smart Chain','burn','季度销毁与 Gas 销毁分别减少供应。',
         '季度销毁及网络燃烧','退出流通。','链上销毁本身不能证明出现 AMM 买盘。')]:
        output.append(dict(symbol=s,name=n,chain=c,kind=k,rule=r,path=p,destination=d,scope=x,
                           source='../research/buyback_bridge/README.md',events=[],changes=[]))
    return output
