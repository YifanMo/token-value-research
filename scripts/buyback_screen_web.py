"""首批广筛中尚未深查的项目和四个原始样本的只读复核。

在仓库根目录运行 projects(root) 或 reviews(root)，离线读取已归档证据。
只有同时核到支付、目标币转出和真实池 Swap 的交易才进入 events。
交易归因独立标注。订单簿、销毁、入库及公告只提供排除说明和证据入口。
"""
import csv
import gzip
import json
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path

RUN = Path('buyback_paths/runs/20261221T125921Z-01')
TRANSFER = '0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef'
V3_SWAP = '0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67'
DEAD = '0x' + '0' * 36 + 'dead'


def _check(ok, name):
    if not ok:
        raise ValueError('广筛证据不一致 ' + name)


def _research(root):
    root = Path(root)
    return root if root.name == 'research' else root / 'research'


def _csv(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def _screen(research):
    return {row['token']: row for row in _csv(research / RUN / 'candidates.csv')}


def _read(path):
    with gzip.open(path, 'rt', encoding='utf-8') as f:
        return json.load(f)


def _rpc(folder, stem):
    return _read(folder / (stem + '.json.gz'))['response']['result']


def _utc(block):
    return datetime.fromtimestamp(int(block['timestamp'], 16), timezone.utc).isoformat().replace('+00:00', 'Z')


def _logs(receipt, tx):
    _check(receipt['transactionHash'] == tx and int(receipt['status'], 16) == 1, tx)
    return {int(log['logIndex'], 16): log for log in receipt['logs']}


def _address(word):
    return '0x' + word[-40:].lower()


def _transfer(log, token, sender, to):
    t = log['topics']
    _check(log['address'] == token and t[0] == TRANSFER and _address(t[1]) == sender
           and _address(t[2]) == to, log['transactionHash'])
    return int(log['data'], 16)


def _words(log):
    raw = bytes.fromhex(log['data'][2:])
    return [int.from_bytes(raw[i:i+32], 'big', signed=True) for i in range(0, len(raw), 32)]


def _clanker(raw, row):
    tx = _rpc(raw, 'clanker_tx')
    receipt = _rpc(raw, 'clanker_rc')
    block = _rpc(raw, 'clanker_block')
    logs = _logs(receipt, tx['hash'])
    time = _utc(block)
    buyer = row['observed_account']
    _check(tx['to'] == buyer == receipt['to'] and row['sample'].endswith(tx['hash'])
           and time == row['sample_or_report_utc'] and block['hash'] == receipt['blockHash'], 'CLANKER')
    token = '0x1bc0c42215582d5a085795f4badbac3ff36d1bcb'
    weth = '0x4200000000000000000000000000000000000006'
    safe = '0x0c793f24556b5a903ccf14fe41f220c0b6a46c8e'
    swap = logs[446]
    pool = swap['address']
    _check(swap['topics'][0] == V3_SWAP and _address(swap['topics'][2]) == buyer, 'V3 Swap')
    delta0, delta1, sqrt_price, _, _ = _words(swap)
    bought = _transfer(logs[444], token, pool, buyer)
    paid = _transfer(logs[445], weth, buyer, pool)
    _check(-delta0 == bought > 0 and delta1 == paid > 0 and logs[447]['address'] == buyer
           and _words(logs[447]) == [paid, bought], 'CLANKER 支付与收款')
    extras = sum(_transfer(logs[i], token, _address(logs[i]['topics'][1]), buyer) for i in (431, 435))
    _check(_transfer(logs[449], token, buyer, safe) == bought + extras, 'CLANKER 合并入库')
    # 两个币精度均为 18。只有交易后价格，不从均价猜测前一状态。
    values = dict(paid=format(D(paid).scaleb(-18), 'f'), amount=format(D(bought).scaleb(-18), 'f'),
                  before=None, after=float(D(sqrt_price)**2 / D(2**192)), move=None)
    leg = dict(pool=pool, poolId='', poolUrl='https://basescan.org/address/' + pool,
               pos='446', input='WETH', output='CLANKER', **values)
    return dict(time=time, block=int(receipt['blockNumber'], 16), id=tx['hash'], url=row['sample']+'#eventlog',
                kind='unknown', label='池内买入，协议归属待核', unit='WETH', pool=pool, legs=[leg],
                note='日志 444 至 447 对齐两笔转账、池成交与执行合约记录。日志 449 合并另两笔入账。尚缺官方授权及成交前池价。',
                **values)


def _example(row):
    url = row['sample']
    return dict(example=url, exampleId=url.rsplit('/', 1)[-1]) if url else {}


def projects(root: Path) -> list[dict]:
    research = _research(root)
    screen = _screen(research)
    raw = research / RUN / 'screen/raw'
    rows = []

    def add(symbol, kind, rule, path, destination, scope, events=None, changes=None):
        row = screen[symbol]
        rows.append(dict(symbol=symbol, name=row['project'], chain=row['chain'], kind=kind,
                         rule=rule, path=path, destination=destination, scope=scope, source=row['source'],
                         events=events or [], changes=changes or [], **_example(row)))

    def change(symbol, time, label, key='secondary'):
        return dict(time=time, label=label, url=screen[symbol][key])

    add('CLANKER', 'unknown', 'Base 上核到一次 WETH 换 CLANKER。执行地址来自第三方适配器，尚缺协议授权。',
        '执行合约 0xfc53…8e04 支付 WETH，V3 池按日志 446 转出 6.13496849 CLANKER。',
        'Safe 0x0c79…6c8e 收到 6.17012079 枚，其中另有两笔转入。',
        '2026-04-02 单笔。可核实池成交，暂不认定为协议回购。', [_clanker(raw, screen['CLANKER'])])
    add('GMX', 'unknown', 'FeeHandler 可接受外部提交人交付的代币，事件名不能确定交付币种。',
        '2025-11-14 提交人交付 200 GMX，取得 1,830.142537 USDC。未定位其采购池。',
        'FeeHandler 收到 GMX。2026-12-20 同入口另一次收到 WETH，该笔池交易未买入 GMX。',
        '两笔对照。交付来源不明，排除在 AMM 统计之外。')
    add('KNC', 'burn', '旧版 Kyber 费用合约用 ETH 兑换旧 KNC 并销毁。',
        '2021-04-13 支出 4.9005574 ETH，经 Kyber 储备取得约 2,992.324704 枚旧币。储备地址不足以确认 AMM。',
        '旧币合约 0xdd97… 的代币等量销毁，与迁移后的 KNC 区分。',
        '旧档案 262 条 KncBurned 记录。没有逐笔可核的具体 AMM 池。')
    add('TREE', 'transfer', '从 Treehouse 公示的储备地址核验入账。',
        '2026-05-12 样本为 Withdraw Balance，约 37,657.535736 TREE 入库。',
        '收款地址 0xcbcc…8d3b。', '单笔入库。未定位购买交易及支付资产。')
    add('LINK', 'transfer', '核对 Chainlink Reserve 的公开储备变化与链上入账。',
        '2026-12-17 转入 151,576.120129199 LINK，与公开记录相符。',
        '储备地址 0x9a70…9ec6。', '单笔入库。未能逐笔对应企业付款、转换及成交池。')
    add('ORCA', 'transfer', 'xORCA 费用分配规则只能确定预算比例。',
        '2025-12-04 暂存账户 J4Y2…RtncS 转出 53.096184 ORCA，指令为 TransferChecked。',
        '此处只核验暂存账户转出。', '一笔转账与一次后续公告。不能据此定位采购时间及池子。',
        changes=[change('ORCA', '2026-01-13T04:21:25.270Z', '议会披露 xORCA 回购比例由 20% 调至 40%')])
    add('EDGE', 'burn', '按 Ethereum 合约地址识别 edgeX 的 EDGE，剔除 Base 同名币。',
        '2026-04-03 样本将 2,528,370.62 枚转入销毁地址。',
        '收款方为 0x…dead。', '旧档案 220 笔转账，未由销毁记录追到具体买入池。')
    add('FOR', 'burn', '按 ForTube 公告核对首笔 FORever 销毁。',
        '2020-10-30 公告所列交易只有一条转账日志，数量为 1,962,432 FOR。',
        '转入销毁地址。', '旧档案 15 笔销毁转账，未核实采购池。')
    add('JTO', 'disclosure', 'Jito DAO 的 CSD 定期采购计划有执行报告。',
        'JIP-41 披露累计用 42,636 JitoSOL 获得约 1,348 万 JTO。',
        '分批处理的库存未逐笔关联至采购。', '2025-09 至 2026-11 两次披露，缺单笔签名及对应池。',
        changes=[change('JTO', '2025-09-04T14:25:58.764Z', 'JIP-17 披露首批定投', 'source'),
                 change('JTO', '2026-11-23T20:47:09.528Z', 'JIP-41 回顾累计执行额')])
    return rows


def _cake_review(folder):
    # 官方指南的原始两笔回执。一笔是铸造，另一笔是归集，均不能反推费用买入。
    cake = '0x0e09fabb73bd3ade0a17ecc321fd13a19e81ce82'
    wallet = '0xceba60280fb0ecd9a5a26a1552b90944770a4a0e'
    chef = '0xa5f8c5dbd5f286960b9d90548680ae5ebff07652'
    tx1 = '0xaadb2bd553d2d939b7a334ba8b61534a9f9b31ee9bf252310dbbfc0b56a92cd1'
    tx2 = '0xc676173e2a416fc9107c9b6e72127da215dbae1c9e25818e79e99decf56957d2'
    for i, tx, date, pos, sender, amount in (
        (1, tx1, '2025-03-21', 378, '0x' + '0'*40, '838904'),
        (2, tx2, '2025-03-24', 501, chef, '7751273.40291112224')
    ):
        receipt = _rpc(folder, 'official' + str(i))
        block = _rpc(folder, 'block_' + str(i))
        _check(_utc(block)[:10] == date and block['hash'] == receipt['blockHash'], tx)
        value = _transfer(_logs(receipt, tx)[pos], cake, sender, wallet)
        _check(D(value).scaleb(-18) == D(amount), tx)
    fee_to = _address(_rpc(folder, 'factory'))
    _check(fee_to == '0x0ed943ce24baebf257488771759f9bf482c39706', 'Pancake V2 feeTo')
    return dict(
        rule='旧版 MasterChef 的未分发铸币与手续费购币都可能进入销毁归集账户。需分别核验来源。',
        path='2025-03-21 日志 378 直接铸造 838,904 CAKE。03-24 日志 501 由 MasterChef V2 转入约 7,751,273.40 CAKE。两笔均未定位买入池。',
        destination='两笔都进入 0xceba…4a0e。下方样本是归集交易，未转至 0x…dead。',
        scope='旧版两笔样本及 2026-10 月报。另查 V2 工厂当前 feeTo 为 0x0ed9…9706，尚未追到费用换成 CAKE 的池成交。',
        source='https://blog.pancakeswap.finance/articles/pancake-swap-cake-burn-mechanics-a-comprehensive-guide',
        example='https://bscscan.com/tx/' + tx2 + '#eventlog', exampleId=tx2)


def reviews(root: Path) -> dict:
    """四个原项目的证据说明。证据链接可核回执或订单，均不输出 AMM 事件。"""
    research = _research(root)
    screen = _screen(research)
    raw = research / RUN / 'screen/raw'
    bridge = research / 'buyback_bridge'
    h = screen['HYPE']
    fills = _csv(bridge / 'hype_trades.csv')
    _check(len(fills) == len({row['tid'] for row in fills}) == 5234
           and sum(D(r['qty_hype']) for r in fills) == D('180685.30')
           and sum(D(r['paid_usdc']) for r in fills) == D('11421863.11678'), 'HYPE 周成交')
    evidence = _read(bridge / 'hype-evidence.json.gz')['data']
    buy = evidence['buyfills']
    _check(buy['request']['user'] == h['observed_account']
           and any(f['tid'] == 584652495043111 and f['coin'] == '@107' and f['side'] == 'B'
                   and h['sample'].endswith(f['hash']) and g['side'] == 'A'
                   and all(g[k] == f[k] for k in ('tid', 'time', 'coin', 'px', 'sz', 'hash'))
                   for f in buy['response'] for g in evidence['counterparty']['response']), 'HYPE 双边成交')
    a = screen['ASTER']
    audit = json.loads((bridge / 'aster/aster-buyback-audit.json').read_text(encoding='utf-8'))
    afills = []
    for i, entry in enumerate(audit['sources'][1:]):
        res = _read(bridge / 'aster' / (entry['source_key'] + '.json.gz'))['result']
        start = 1797638400000 + 43200000*i
        _check(res['address'].lower() == '0xa0edbabcb48034e368de286b49f9603c7afa1b60'
               and all(start <= f['time'] < start + 43200000 and f['side'] == 'BUY'
                       and f['symbol'] == 'ASTERUSDT' for f in res['fills']), 'ASTER 索引')
        afills.extend(res['fills'])
    _check(len(afills) == 1563 and sum(D(f['qty']) for f in afills) == D('356219.87')
           and sum(D(f['price'])*D(f['qty']) for f in afills) == D('145738.8434808'), 'ASTER 价量')
    burn = _logs(_rpc(raw, 'aster_rc'), _example(a)['exampleId'])[359]
    _check(_transfer(burn, '0x000ae314e2a2172a039b26378814c252734f556a', a['observed_account'], DEAD)
           == D('2721732.41').scaleb(18), 'ASTER 销毁')
    b = screen['BNB']
    tx = _rpc(raw, 'bnb_tx')
    logs = _logs(_rpc(raw, 'bnb_rc'), tx['hash'])
    _check(b['sample'].endswith(tx['hash']) and not logs and tx['to'] == DEAD
           and int(tx['value'], 16) == D('1646196.441').scaleb(18), 'BNB 销毁')
    return {
        'HYPE': dict(
            rule='手续费进入 Assistance Fund。系统账户 0xfefe…fefe 在 HyperCore 现货订单簿买入 HYPE。',
            path='2026-12-20 另取 @107 成交编号 584652495043111，买方与卖方记录均为 152.4 HYPE，单价 65.615 USDC。',
            destination='协议将基金内的 HYPE 视为永久退出供应。订单簿有成交哈希，没有 AMM 池。',
            scope='2026-12-13 至 19 日共 5,234 个不同成交编号，支付 11,421,863.11678 USDC 买入 180,685.30 HYPE。次日样本另列。',
            source=h['source'], **_example(h)),
        'ASTER': dict(
            rule='分别核对 Aster 现货成交索引与 BSC 储备地址的销毁转账。',
            path='2026-12-19 对 0xa0ed…1b60 分两个半日查询 aster_spotUserFills。1,563 条买单成交共支出 145,738.8434808 USDT，买入 356,219.87 ASTER。',
            destination='另核 2026-10-19 的 BSC 销毁样本，日志 359 从 0x59d8…3b19 转 2,721,732.41 ASTER 到 0x…dead。',
            scope='一天现货索引及一笔异期销毁。接口未给逐笔交易哈希和池地址，两组记录无法配对。',
            source=a['source'], **_example(a)),
        'BNB': dict(
            rule='季度销毁与 BEP-95 燃气费销毁分开核验。这里跟踪季度记录。',
            path='2026-10-19 第 37 次季度销毁在 BSC 以原生币转账发出 1,646,196.441 BNB。',
            destination='收款为 0x…dead。成功回执无日志，未见 AMM 兑换。',
            scope='2017-10 至 2026-10。前 36 期旧档案含 17 期节点核验与 19 期浏览器确认，本次另核第 37 期。销毁数不能作为市场买入量。',
            source=b['source'], **_example(b)),
        'CAKE': _cake_review(research.parent / 'data/amm-checks/cake')
    }
