"""从冻结回执重建以太坊目标币买入方向的池级成交。无网络访问或文件写入。

每个哈希只列一次。买方订单金额不填充池端数量。CoW 多方撮合按关联展示。
计价采用每单位目标币的输入币数量，move 为百分数，缺少前态时不估算。
"""
import csv
import gzip
import json
from datetime import datetime, timezone
from decimal import Decimal as D, localcontext
from pathlib import Path

RUNS = ("20261221T125921Z-01", "20261221T131540Z-02", "20261221T133240Z-03")
EXPLORER = "https://etherscan.io/"
MGR = "0x000000000004444c5dc75cb358380d2e3de08a90"
REZ_POOL = "0xe7e64a776c0c57da08b21758e556a6704857c0a6f566f60f583ffe261b13baef"
# PoolKey (原生 ETH, 目标币, 3000, 60, 无钩子)。按完整池 ID 识别。
ETH_POOLS = {
    "COW": "0xc54493a23ae7d31ebee8a668f1ebf9fd7046ac98670612cc7d9bafd47c7ed963",
    "AAVE": "0x1c60dc7ce348dc9f1e8992c027350acfda4ba66e2365aa87cbdd98c490185088",
}
WITHDRAWAL = "0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65"
SETTLEMENT = "0x9008d19f58aabd9ed0d60971565aa8510560ab41"
WRAP_POOL = "0xa59d3ecf8bceec557424e4fa3a3a1f4eebc45299"
WRAP_IN = "0xa250cc729bb3323e7933022a67b52200fe354767"
WRAP_OUT = "0x11ae90c143c310c891172c36a79742d0825a0257"
ZERO = "0x" + "0" * 40
WETH = "0xc02aaa39b223fe8d0a0e5c4f27ead9083c756cc2"
USDC = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
# 两币地址交叉来源为首批 paths/sky/sources/contracts.sol 的 WSTETH 和 GNO。
WSTETH = "0x7f39c581f595b53c5cb19bd0b3f8da6c935e2ca0"
GNO = "0x6810e776880c02933d47db1b9fc05908e5386b96"
BAL2 = "0xba12222222228d8ba445958a75a0704d566bf2c8"
BAL3 = "0xba1333333333a1ba1108e8412f11850a5c319ba9"
BAL_SWAP = {
    BAL2: "0x2170c741c41531aec20e7c107c24eecfdd15e69c9bb0a8dd37b1840b9e0b207b",
    BAL3: "0x0874b2d545cb271cdbda4e093020c452328b24af12382ed62c4d00f5c26709db",
}
# 固定本次审阅的 Vault、池标识与代币组合。V2 以完整 bytes32 区分，V3 为独立池地址。
BAL_MARKETS = {
    (BAL2, "0xde8c195aa41c11a0c4787372defbbddaa31306d2000200000000000000000181"): (WETH, "COW"),
    (BAL2, "0x92762b42a06dcdddc5b7362cfb01e631c4d44b40000200000000000000000182"): (GNO, "COW"),
    (BAL2, "0x3de27efa2f1aa663ae5d458857e731c129069f29000200000000000000000588"): (WSTETH, "AAVE"),
    (BAL3, "0xd321300ef77067d4a868f117d37706eb81368e98"): (WETH, "COW"),
    (BAL3, "0x0b118338b9edd9da0638c7411a65bd11e8fb4083"): (WETH, "COW"),
    (BAL3, "0x9d1fcf346ea1b073de4d5834e25572cc6ad71f4d"): (WETH, "AAVE"),
}
TOKENS = {
    "REZ": "0x3b50805453023a91a8bf641e279401a0b23fa6f9",
    "AAVE": "0x7fc66500c84a76ad7e9c93437bfc5ac33e2ddae9",
    "COW": "0xdef1ca1fb7fbcdc777520aa7f396b4e015f497ab",
    "FLUID": "0x6f40d4a6237c257fff2db00fa0510deeecd303eb",
}
QUOTES = {
    WETH: ("WETH", 18),
    WSTETH: ("wstETH", 18),
    GNO: ("GNO", 18),
    USDC: ("USDC", 6),
    "0xdac17f958d2ee523a2206206994597c13d831ec7": ("USDT", 6),
    "0x514910771af9ca656af840dff83e8264ecf986ca": ("LINK", 18),
    "0x1f9840a85d5af5bf1d1762f925bdaddc4201f984": ("UNI", 18),
}
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
TRADE = "0xa07a543ab8a018198e99ca0184c93fe9050a79400a0a723441f84de1d972cc17"
V4 = "0x40e9cecb9f5f1f1c5b9c97dec2917b7ee92e57ba5563708daca94dd84ad7112f"
V3 = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
V2 = "0xd78ad95fa46c994b6551d0da85fc275fe613ce37657fb8d5e3d130840159d822"
SYNC = "0x1c411e9a96e071241c2f21f7726b17ae89e3cab4c78be50e062b03a9fffbbad1"
BUYBACK = "0x8f05f94eed0b7316abb05990df81da789c0a1f51415a0ff7e8b03f58826018cb"


def _check(test, msg):
    if not test:
        raise ValueError(msg)


def _csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _read(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def _source(path):
    return f"../research/buyback_paths/runs/{path.parent.parent.name}/paths/{path.name}/README.md"


def _change(row, label):
    return dict(time=row["utc"].replace("+00:00", "Z"), label=label,
                url=EXPLORER + "tx/" + row["tx"] + "#eventlog")


def _actors(*pairs):
    return [dict(label=label, address=a, url=EXPLORER + "address/" + a)
            for label, a in pairs]


def _addr(topic):
    return "0x" + topic[-40:].lower()


def _sig(log):
    return (log["topics"] or [""])[0]


def _pos(log):
    return int(log["logIndex"], 16)


def _words(data):
    return [int.from_bytes(bytes.fromhex(data[i:i + 64]), "big", signed=True)
            for i in range(2, len(data), 64)]


def _units(n, decimals=18):
    return format(D(n).scaleb(-decimals), "f")


def _batches(path):
    by_tx = {}
    for f in sorted((path / "raw").glob("receipts_*.json.gz")):
        for response in _read(f)["response"]:
            receipt = response["result"]
            tx = receipt["transactionHash"]
            _check(tx not in by_tx, f"重复回执 {tx}")
            by_tx[tx] = receipt
    return by_tx


def _receipt(path, tx, prior=None):
    path_rc = path / "chain" / ("receipt_" + tx + ".json.gz")
    if prior and not path_rc.exists():
        path_rc = path / "raw" / (prior + ".json.gz")
    return _read(path_rc)["response"]["result"]


def _logs(r, receipt):
    tx = r["tx"]
    block = int(r["block"])
    _check(receipt["transactionHash"] == tx and receipt["status"] == "0x1"
           and int(receipt["blockNumber"], 16) == block, f"交易不匹配 {tx}")
    logs = sorted(receipt["logs"], key=_pos)
    _check(len(set(map(_pos, logs))) == len(logs) and all(
        x["transactionHash"] == tx and not x.get("removed") and
        x["blockHash"] == receipt["blockHash"] for x in logs), f"日志不匹配 {tx}")
    if logs[0].get("blockTimestamp"):
        utc = datetime.fromtimestamp(int(logs[0]["blockTimestamp"], 16), timezone.utc)
        _check(utc.isoformat().replace("+00:00", "Z") == r["utc"], f"时间不匹配 {tx}")
    return logs


def _flows(logs):
    return [(_pos(x), x["address"], _addr(x["topics"][1]), _addr(x["topics"][2]),
             int(x["data"], 16)) for x in logs if _sig(x) == TRANSFER
            and len(x["topics"]) == 3 and len(x["data"]) == 66]


def _reaches(flows, token, payment, end, cutoff):
    """只追踪同币种、按日志顺序到达目标的资金边。中间钱包如混同资金仅证实关联。"""
    start, _, _, recipient, _ = payment
    seen = {recipient}
    for i, asset, src, dst, amount in flows:
        if start < i < cutoff and asset == token and amount > 0 and src in seen:
            seen.add(dst)
    return end in seen


def _prices(before, after):
    if before is None or after is None:
        return dict(before=None, after=None, move=None)
    _check(before > 0 and after > 0, "价格必须为正")
    return dict(before=float(before), after=float(after), move=float((after / before - 1) * 100))


def _leg(x, sym, quote, paid, amount, before=None, after=None, wrapped=False):
    pool = x["address"]
    pid = x["topics"][1] if _sig(x) == V4 else ""
    url = ("https://app.uniswap.org/explore/pools/ethereum/" + pid if pid
           else EXPLORER + "address/" + pool)
    unit, decimals = QUOTES[quote]
    prefix = "fw" if wrapped else ""
    return dict(pool=pool, poolId=pid, poolUrl=url, pos=_pos(x),
                input=prefix + unit, output=prefix + sym,
                paid=_units(paid, decimals), amount=_units(amount), **_prices(before, after))


def _event(r, kind, label, note, legs):
    _check(legs and len({_leg["pos"] for _leg in legs}) == len(legs), "腿为空或重复")
    units = {leg["input"].removeprefix("fw") for leg in legs}
    pools = {(leg["pool"], leg["poolId"]) for leg in legs}
    a, b = None, None
    if len(pools) == 1 and all(leg["move"] is not None for leg in legs):
        a, b = D(str(legs[0]["before"])), D(str(legs[-1]["after"]))
    return dict(time=r["utc"], block=int(r["block"]), id=r["tx"],
                url=EXPLORER + "tx/" + r["tx"] + "#eventlog", kind=kind, label=label,
                paid=format(sum(D(leg["paid"]) for leg in legs), "f") if len(units) == 1 else None,
                unit=next(iter(units)) if len(units) == 1 else "",
                amount=format(sum(D(leg["amount"]) for leg in legs), "f"),
                pool=legs[0]["pool"] if len(pools) == 1 else f"{len(pools)} 个池",
                note=note, legs=legs, **_prices(a, b))


def _trade(r, sym, logs, flows, credit, receiver, paid, net):
    """校验 CoW Trade 的 UID、目标币、两端金额与买方的实际收币。"""
    tx = r["tx"]
    i = int(r.get("trade_log") or r["log"])
    uid = r.get("uid") or r["order_uid"]
    log, = (x for x in logs if _pos(x) == i)
    w = _words(log["data"])
    owner = _addr(log["topics"][1])
    paid_token = r.get("input_address") or WETH
    _check(w[0] == int(paid_token, 16) and owner == "0x" + uid[66:106]
           and owner == (r.get("buyer") or r.get("owner") or "0xba3cb449bd2b4adddbc894d8697f5170800eadec"),
           f"付款资产或订单所有人不符 {tx}")
    # ETHFlow 偶尔会在同笔提交两张等额 WETH 委托。核对同额转账计数，
    # 不猜某条付款日志属于哪张订单。目标币、UID 和最终收币另行核对。
    transfers = [f for f in flows if f[1:] == (paid_token, owner, SETTLEMENT, paid)]
    matching = [x for x in logs if x["address"] == SETTLEMENT and _sig(x) == TRADE
                and _addr(x["topics"][1]) == owner and _words(x["data"])[0:3:2] == [w[0], paid]]
    _check(len(transfers) == len(matching) > 0, f"结算付款数量不符 {tx}")
    if r.get("debit_log") or r.get("pay_log"):
        _check(int(r.get("debit_log") or r["pay_log"]) in {f[0] for f in transfers},
               f"付款日志不符 {tx}")
    _check(log["address"] == SETTLEMENT and _sig(log) == TRADE
           and uid[2:] in log["data"] and w[1] == int(TOKENS[sym], 16)
           and w[2:4] == [paid, net] and i < credit, f"订单不匹配 {tx}")
    _check((credit, TOKENS[sym], SETTLEMENT, receiver, net) in flows, f"收款不匹配 {tx}")


def _rez_prices(root):
    """价格窗口只覆盖公告日起的 157 笔，缺失时不向前套用。"""
    p = root / "research/buyback_microstructure/rez"
    meta = _read(p / "windows.json.gz")
    state = _read(p / "state.json.gz")
    _check(meta["pool"] == state["pool"] == REZ_POOL and meta["address"] == MGR
           and meta["swap"] == V4, "REZ 池不匹配")
    prices = {}
    for r in _csv(p / "events.csv"):
        block = r["block"]
        ls = sorted(meta["windows"][block], key=lambda l: (int(l["blockNumber"], 16), _pos(l)))
        idx = [i for i, x in enumerate(ls) if x["transactionHash"] == r["tx"]]
        _check(idx and idx == list(range(idx[0], idx[-1] + 1)), "REZ 多腿不连续")
        if idx[0]:
            prior = _words(ls[idx[0] - 1]["data"])[2]
        else:
            prior = _words(state["state"][block])[0]
        for i in idx:
            x = ls[i]
            _check(x["address"] == MGR and x["topics"][:2] == [V4, REZ_POOL]
                   and not x.get("removed"), "REZ 价格窗口不匹配")
            current = _words(x["data"])[2]
            prices[(r["tx"], _pos(x))] = (prior, current)
            prior = current
    return prices


def _rez(root, first, later):
    main = _csv(first / "rez_trades.csv")
    other = _csv(later / "extra_orders.csv")
    prices, receipts, events = _rez_prices(root), _batches(first), []
    for rows, official in ((main, True), (other, False)):
        for r in rows:
            tx = r["tx"]
            r["utc"] = (r["settled"] if official else r["utc"]).replace("+00:00", "Z")
            rc = receipts[tx] if official else _receipt(later, tx)
            ls = _logs(r, rc)
            flows = _flows(ls)
            cutoff = int(r["rez_credit_log"] if official else r["credit_log"])
            buyer = ("0x7d7445b6e7098efbdeafa4a24f443847d5daa262" if official else
                     "0x6b314f71a7b9e59c367cb720c987bedc0744ed10")
            paid = int(r["paid_weth_raw"] if official else r["sold_weth_wei"])
            net = int(r["received_rez_raw"])
            _trade(r, "REZ", ls, flows, cutoff, buyer, paid, net)
            legs = []
            for x in ls:
                if x["address"] != MGR or x["topics"][:2] != [V4, REZ_POOL]:
                    continue
                out, usdc, sqrtp, _, _, fee = _words(x["data"])
                _check(out > 0 > usdc and fee == 10000, "REZ 方向或费档变化")
                i = _pos(x)
                payment, = (f for f in flows if i < f[0] < cutoff and f[1] == TOKENS["REZ"]
                            and f[2] == MGR and f[4] == out)
                _check(any(f[1] == USDC and f[3] == MGR and f[4] == -usdc for f in flows)
                       and _reaches(flows, TOKENS["REZ"], payment, SETTLEMENT, cutoff),
                       f"REZ 池与结算不相连 {tx}")
                before, after = None, None
                if (tx, i) in prices:
                    prev, final = prices[(tx, i)]
                    _check(final == sqrtp, "REZ 回执与窗口价格不一致")
                    before = D(prev * prev) * 10**12 / 2**192
                    after = D(final * final) * 10**12 / 2**192
                legs.append(_leg(x, "REZ", USDC, -usdc, out, before, after))
            _check(len(legs) == int(r["pool_legs"] if official else r["target_pool_buys"]),
                   f"REZ 池腿不匹配 {tx}")
            if official:
                label = "公告钱包关联买入"
                note = "公告日前成交，按后来披露的钱包追认。" if r["utc"][:10] < "2025-11-05" else ""
            else:
                label = "其他付款方关联买入"
                note = "授权待核。" + ("后转给公告钱包。" if r["next_transfer_to_official"] == "1"
                                       else "后转给 ezREZ。")
            note += (f"CoW 日志 {r['trade_log']} 支付 {_units(paid)} WETH，日志 {cutoff} 收到 "
                     f"{_units(net)} REZ。表中数量为同笔关联池流量，未分摊给订单。")
            events.append(_event(r, "linked", label, note, legs))
    transfers = _csv(later / "transfers.csv")
    change = next(x for x in transfers if x["tx"].startswith("0x748f585e3ef5b28a"))
    order = next(r for r in other if r["next_transfer_to_official"] == "1")
    handoff, = (x for x in transfers if x["tx"] == order["handoff_hash"]
                and x["sender"] == "0x6b314f71a7b9e59c367cb720c987bedc0744ed10"
                and x["recipient"] == main[0]["receiver"] and x["raw"] == order["received_rez_raw"])
    _check(int(handoff["block"]) - int(order["block"]) == int(order["handoff_gap_blocks"]),
           "REZ 首次转交区块不符")
    return dict(symbol="REZ", name="Renzo", chain="Ethereum", kind="linked",
                actors=_actors(("公告钱包", main[0]["receiver"]), ("其他付款方", buyer),
                               ("ETHFlow", main[0]["owner"]), ("CoW 结算", SETTLEMENT),
                               ("Uniswap v4 池管理器", MGR)),
                rule="按 CoW 订单编号核收款，再核 Uniswap v4 同笔 REZ/USDC 池的支付、流出和回款路径。池流量与订单实收分列。",
                path="付款钱包 → ETHFlow → CoW 结算，关联 REZ/USDC 1% 池",
                destination="公告钱包或其他付款方收币。后续转入 ezREZ、dead 及归集不重复计入。",
                scope="公告钱包 2025-10-08 至 2026-02-04 共 225 笔，其他付款方 2025-09-12 至 11-24 共 14 笔。仅公告日起 157 笔有完整前价。",
                source=_source(later), events=events,
                changes=[_change(main[0], "公告钱包首笔已核成交，身份为事后追认"),
                         _change(change, "中转账户归集旧库存，排除重复买入"),
                         _change(handoff, "另一付款方开始转给公告钱包，授权待核")])


def _v2_prices(logs, x, zero_out, paid, amount):
    """同池 Sync 更新后即发 Swap。用增减量还原此前储备。"""
    sync = next((y for y in logs if y["address"] == x["address"]
                 and _pos(y) == _pos(x) - 1 and _sig(y) == SYNC), None)
    if not sync:
        return None, None
    a, b = _words(sync["data"])
    supply, reserve = (a, b) if zero_out else (b, a)
    return D(reserve - paid) / (supply + amount), D(reserve) / supply


def _wrapped_fluid(logs, x, flows, target, cutoff):
    """V2 式映射资产对。只接受两个包装方向的逐单位等额兑换。"""
    i = _pos(x)
    zero_in, paid, amount, one_out = _words(x["data"])
    _check(zero_in == one_out == 0 and paid > 0 and amount > 0, "FLUID 映射池方向变化")
    who = _addr(x["topics"][2])
    incoming, = (f for f in flows if f[0] < i and f[1:] == (WRAP_IN, ZERO, WRAP_POOL, paid))
    outgoing, = (f for f in flows if f[0] < i and f[1:] == (WRAP_OUT, WRAP_POOL, who, amount))
    burn, = (f for f in flows if i < f[0] < cutoff and f[1:] == (WRAP_OUT, who, ZERO, amount))
    redeemed, = (f for f in flows if burn[0] < f[0] < cutoff and f[1] == TOKENS["FLUID"]
                 and f[2] == WRAP_OUT and f[4] == amount)
    _check(incoming[0] < outgoing[0] and any(f[0] < incoming[0] and f[1] == WETH
           and f[3] == WRAP_IN and f[4] == paid for f in flows)
           and _reaches(flows, TOKENS["FLUID"], redeemed, target, cutoff), "映射资产路径断开")
    return _leg(x, "FLUID", WETH, paid, amount, *_v2_prices(logs, x, True, paid, amount),
                wrapped=True)


def _balancer_leg(x, sym, flows, target, cutoff, used):
    """只认 Swap 指定的币对和独立池，要求两端唯一等额划转且可追至本次结算。"""
    vault, topics = x["address"], x["topics"]
    if len(topics) != 4 or topics[0] != BAL_SWAP[vault]:
        return None
    pid = topics[1] if vault == BAL2 else _addr(topics[1])
    quote, token = map(_addr, topics[2:])
    if BAL_MARKETS.get((vault, pid)) != (quote, sym) or token != TOKENS[sym]:
        return None
    if vault == BAL3 and topics[1][2:26] != "0" * 24:
        return None
    values = _words(x["data"])
    if len(values) != (2 if vault == BAL2 else 4) or min(values[:2]) <= 0:
        return None
    paid, amount = values[:2]
    # Vault 收款可能在 Swap 前或之后出现。仅有净额、内部余额或其他代币时不计。
    inputs = [f for f in flows if f[0] < cutoff and f[1] == quote and f[3] == vault and f[4] == paid]
    outputs = [f for f in flows if _pos(x) < f[0] < cutoff and f[1] == token
               and f[2] == vault and f[4] == amount]
    if len(inputs) != 1 or len(outputs) != 1:
        return None
    if not _reaches(flows, token, outputs[0], target, cutoff):
        return None
    transfers = {inputs[0][0], outputs[0][0]}
    _check(used.isdisjoint(transfers), "同笔 Balancer 池共享划转，不能重复归因")
    used.update(transfers)
    leg = _leg(x, sym, quote, paid, amount)
    leg.update(poolId=pid, poolUrl=EXPLORER + "address/" + pid[:42])
    return leg


def _native_leg(x, sym, logs, flows, cutoff):
    """只能确认同额 WETH 解包和池端 ETH 数量，不能从 ERC-20 日志推断原生币实际发送方。"""
    spent, out = _words(x["data"])[:2]
    if not spent < 0 < out:
        return None
    ws = [l for l in logs if l["address"] == WETH and _sig(l) == WITHDRAWAL
          and len(l["topics"]) == 2 and int(l["data"], 16) == -spent]
    if len(ws) != 1 or _pos(ws[0]) >= cutoff:
        return None
    if sum(l["address"] == MGR and _sig(l) == V4 and _words(l["data"])[0] == spent
           for l in logs) != 1:
        return None
    outputs = [f for f in flows if _pos(x) < f[0] < cutoff and f[1] == TOKENS[sym]
               and f[2] == MGR and f[4] == out]
    if len(outputs) != 1 or not _reaches(flows, TOKENS[sym], outputs[0], SETTLEMENT, cutoff):
        return None
    actor = _addr(ws[0]["topics"][1])
    if actor not in (SETTLEMENT, _addr(x["topics"][2]), outputs[0][3]):
        return None
    leg = _leg(x, sym, WETH, -spent, out)
    leg.update(input="ETH", withdrawal=_pos(ws[0]))
    return leg


def _market_legs(sym, logs, flows, target, cutoff):
    """先从目标币实际转出定位交易池，再找同额输入及到 DSA / CoW 的逐跳转账。"""
    token, legs = TOKENS[sym], []
    vault_transfers = set()
    for x in logs:
        i, sig, pool = _pos(x), _sig(x), x["address"]
        if sym in ETH_POOLS and pool == MGR and x["topics"][:2] == [V4, ETH_POOLS[sym]]:
            piece = _native_leg(x, sym, logs, flows, cutoff) if i < cutoff else None
            if piece:
                legs.append(piece)
            continue
        if i < cutoff and pool in BAL_SWAP and sym in ("COW", "AAVE"):
            piece = _balancer_leg(x, sym, flows, target, cutoff, vault_transfers)
            if piece:
                legs.append(piece)
            continue
        if i >= cutoff or sig not in (V2, V3, V4):
            continue
        if sym == "FLUID" and pool == WRAP_POOL and sig == V2:
            legs.append(_wrapped_fluid(logs, x, flows, target, cutoff))
            continue
        if sig == V4 and pool != MGR:
            continue
        w = _words(x["data"])
        if sig == V2:
            if not ((w[0] == w[3] == 0) or (w[1] == w[2] == 0)):
                continue
            a, b = w[0] - w[2], w[1] - w[3]
        elif sig == V3:
            a, b = w[:2]
        else:
            # v4 的正负号以调用者为准。复用同一管理器时还需单独匹配两端转账。
            a, b = -w[0], -w[1]
        if a * b >= 0:
            continue
        paid, out = max(a, b), -min(a, b)
        payments = [f for f in flows if f[1] in QUOTES and f[1] not in (WSTETH, GNO)
                    and f[3] == pool and f[4] == paid
                    and (f[0] < i or sig == V4) and f[0] < cutoff]
        outputs = [f for f in flows if f[1] == token and f[2] == pool and f[4] == out
                   and f[0] < cutoff and (f[0] > i if sig == V4 else
                   f[0] < i and f[3] == _addr(x["topics"][2]))]
        if len(outputs) != 1 or len(payments) != 1:
            continue
        quote = payments[0][1]
        if (token < quote) != (a < 0):
            continue
        if not _reaches(flows, token, outputs[0], target, cutoff):
            continue
        prices = (None, None)
        if sig == V2 and QUOTES[quote][1] == 18:
            prices = _v2_prices(logs, x, a < 0, paid, out)
        legs.append(_leg(x, sym, quote, paid, out, *prices))
    return legs


def _router_calls(path, r, native, logs):
    """在同一调用路径核验代理原生币支出，并只认路由子树中执行的池。"""
    def at(node, indexes):
        for index in indexes[1:]:
            _check("error" not in node, "回滚分支")
            node = node["calls"][index]
        _check(node["type"] == "CALL" and "error" not in node
               and int(node["value"], 16) == int(r["paid_raw"]), "ETH 支付链不匹配")
        return node

    def descend(node):
        if "error" in node:
            return
        yield node
        for child in node.get("calls", []):
            yield from descend(child)

    tx = r["tx"]
    trace = _read(path / "chain" / ("trace_" + tx + ".json.gz"))
    _check(trace["query"]["params"][0] == tx, "回放交易不匹配")
    origin = trace["response"]["result"]
    pay, route = ([int(i) for i in native[k].split(".")] for k in ("pay_call", "router_call"))
    paid, router = at(origin, pay), at(origin, route)
    _check(pay < route and pay[:-1] == route[:len(pay) - 1] and paid["from"] == r["payer"]
           and paid["to"] == router["from"] == r["dsa"] and router["to"] == native["router"],
           "DSA 付款路径不匹配")
    calls = list(descend(router))
    wrapped = [n for n in calls if n.get("to") == WRAP_POOL]
    if wrapped:
        # 路由器在该池执行 swap 前调用 getReserves。由该独立读数复核 Sync 倒推值。
        reserves, = (n for n in wrapped if n["type"] == "STATICCALL" and n["input"] == "0x0902f1ac")
        swap, = (n for n in wrapped if n["type"] == "CALL" and n["input"].startswith("0x022c0d9f"))
        synced, = (l for l in logs if _sig(l) == SYNC and l["address"] == WRAP_POOL)
        exchanged, = (l for l in logs if _sig(l) == V2 and l["address"] == WRAP_POOL)
        x, y = _words(synced["data"])
        _, paid_in, taken, _ = _words(exchanged["data"])
        _check(wrapped.index(reserves) < wrapped.index(swap)
               and _words(reserves["output"])[:2] == [x + taken, y - paid_in],
               "映射池预读储备与 Sync 不一致")
    return {node["to"] for node in calls if node["type"] == "CALL"}


def _fluid(path):
    events = []
    trades = _csv(path / "trades.csv")
    native = {row["tx"]: row for row in _csv(path / "native.csv")}
    for r in trades:
        ls = _logs(r, _receipt(path, r["tx"], "fluid_buy_rc"))
        flows = _flows(ls)
        cutoff = int(r["return_log"])
        net = int(r["out_raw"])
        log, = (x for x in ls if _pos(x) == int(r["log"]))
        _check(_sig(log) == BUYBACK and log["address"] == r["payer"]
               and _addr(log["topics"][2]) == TOKENS["FLUID"]
               and _words(log["data"]) == [int(r["paid_raw"]), net]
               and (cutoff, TOKENS["FLUID"], r["dsa"], r["payer"], net) in flows,
               "FLUID 代理回款不符")
        markets = _router_calls(path, r, native[r["tx"]], ls)
        legs = [leg for leg in _market_legs("FLUID", ls, flows, r["dsa"], cutoff)
                if leg["pool"] in markets]
        if not legs:
            continue
        note = (f"{r['connector']}。代理支出 {r['eth']} ETH，日志 {cutoff} 收到 {r['fluid']} FLUID。"
                "池端合计仅含可核交易，可能还有其他来源或转出费用。")
        if any(leg["pool"] == WRAP_POOL for leg in legs):
            note += "fw 表示等量包装和赎回的映射币，按 1:1 换算。"
        events.append(_event(r, "direct", "代理经智能账户买入", note, legs))
    upgrade = next(r for r in _csv(path / "changes.csv") if r["event"] == "Upgraded"
                   and r["block"] == "23681348")
    gross = sum(D(e["amount"]) for e in events)
    net_total = sum(D(_units(r["out_raw"])) for r in trades)
    return dict(symbol="FLUID", name="Fluid", chain="Ethereum", kind="direct",
                actors=_actors(("回购代理", trades[0]["payer"]), ("DSA", trades[0]["dsa"]),
                               ("映射 WETH", WRAP_IN), ("映射 FLUID", WRAP_OUT)),
                rule="核对代理付款、路由调用、池两端划转和 DSA 回款。映射池另核同额铸出与赎回，用交易前 getReserves 和交易后 Sync 核对价格。",
                path="授权钱包 → 回购代理 → DSA 聚合器 → 各交易池 → DSA → 代理",
                destination="回购代理收币，后续转库不重复计入。",
                scope=(f"2025-11-02 至 2026-12-21 12:48 UTC。可核池端毛额 {gross:,.6f} FLUID，"
                       f"代理实收 {net_total:,.6f} FLUID，实收多 {net_total - gross:,.6f} 枚。"
                       "差额受未定位的来源和路由费用等影响。fw 标识映射币。多池交易按腿查看价格。"),
                source=_source(path), events=events, changes=[
                    _change(upgrade, "启用本版代理实现和执行权限"),
                    _change(_csv(path / "treasury.csv")[-1], "末次已核归集，排除库存转移")])


def _orders(path, sym):
    aave = sym == "AAVE"
    batches = _batches(path) if aave else {}
    main = _csv(path / "trades.csv")
    others = [] if aave else _csv(path / "linked.csv")
    events = []
    for rows, verified in ((main, True), (others, False)):
        for r in rows:
            rc = batches[r["tx"]] if aave else _receipt(path, r["tx"], "cow_rc")
            ls = _logs(r, rc)
            flows = _flows(ls)
            credit = int(r["credit_log"])
            cost = int(r["paid_raw"] if aave else r["weth_raw"])
            net = int(r[sym.lower() + "_raw"])
            _trade(r, sym, ls, flows, credit, r["receiver"], cost, net)
            legs = _market_legs(sym, ls, flows, SETTLEMENT, credit)
            if not legs:
                continue
            label = ("Steward 委托关联买入" if aave else
                     "官方 Safe 委托关联买入" if verified else "其他付款方关联买入")
            unit = r["input"] if aave else "WETH"
            paid = r["paid"] if aave else r["weth"]
            note = ("" if verified else "付款授权待核。") + (
                f"CoW 日志 {r.get('trade_log') or r['log']} 支付 {paid} {unit}，"
                f"日志 {credit} 收到 {_units(net)} {sym}。仅展示流入结算合约的关联池买入，无法拆分给单一委托。")
            for leg in legs:
                if "withdrawal" in leg:
                    note += (f"V4 日志 {leg['pos']} 的 ETH 支出与 WETH 解包日志 {leg['withdrawal']} "
                             "唯一等额，未核原生 ETH 实际转账人。")
            events.append(_event(r, "linked", label, note, legs))
    changes = _csv(path / "changes.csv")
    if aave:
        timeline = [_change(changes[0], "首份已核分时委托"),
                    _change(next(x for x in changes if x["asset"] == "WETH"), "分片支付改用 WETH"),
                    _change(_csv(path / "refunds.csv")[-1], "撤销末份委托并退回余额")]
        scope = "2025-11-24 至 2026-05-04 UTC，检查 494 笔。仅列能核池的关联成交。此后至 12 月 21 日未见本合约新发 AAVE 委托。"
    else:
        timeline = [_change(r, r["observation"]) for r in changes if r["observation"] != "参数沿用或更新"]
        scope = ("2025-07-22 至 2026-12-21 UTC。核查官方 1,130 笔及其他付款人 17 笔，只列"
                 f"有资金链的池。其中其他付款人 {sum(e['label'].startswith('其他') for e in events)} 笔，授权待核。")
    scope += "原生 ETH 池须有唯一等额 WETH 解包和目标币回款链。未核原生币转账人。"
    return dict(symbol=sym, name="Aave" if aave else "CoW Protocol", chain="Ethereum",
                actors=_actors(("Steward" if aave else "费用钱包", main[0]["buyer"]),
                               ("Collector" if aave else "回购钱包", main[0]["receiver"]),
                               ("CoW 结算", SETTLEMENT)),
                kind="linked", rule="按 CoW 订单、实收、池 Swap 和等额划转追到结算合约。Balancer 按 Vault 的池 ID 或池地址拆分。只计关联流量，排除未定位到池的撮合。",
                path=("Collector → Swap Steward → CoW 结算 → Collector" if aave else
                      "费用钱包或回购钱包 → CoW 结算 → 收款钱包"),
                destination="Collector 收取 AAVE。" if aave else "收款后部分转入求解器奖励钱包。",
                scope=scope, source=_source(path), events=events, changes=timeline)


def _ldo(path):
    test, = _csv(path / "trades.csv")
    active = next(r for r in _csv(path / "events.csv") if r["event"] == "Activated")
    return dict(symbol="LDO", name="Lido", chain="Ethereum", kind="test",
                rule="唯一成交为 Safe 手动测试。CoW 经 Bebop 与报价方交换，未见可核实的 AMM 池，已排除。",
                path="Safe → Stonks → CoW → Bebop 报价方 → 国库",
                destination="国库收到 LDO，资金授权待核。",
                scope="2026-07-10 至 12 月 21 日 UTC，116 次预算核算全部跳过拨款。",
                source=_source(path), events=[], changes=[_change(active, "激活预算分配合约"),
                    _change(test, "手动测试成交，经报价方交付，未计入池级统计")])


def projects(root: Path) -> list[dict]:
    root = Path(root)
    first, second, third = (root / "research/buyback_paths/runs" / run / "paths" for run in RUNS)
    with localcontext() as ctx:
        ctx.prec = 60
        data = [_orders(first / "aave", "AAVE"), _rez(root, first / "rez-uni", third / "rez"),
                _fluid(third / "fluid"), _orders(second / "cow", "COW"), _ldo(second / "ldo")]
    for project in data:
        events = project["events"]
        _check(len(events) == len({e["id"] for e in events}), "重复成交哈希 " + project["symbol"])
        events.sort(key=lambda e: (e["block"], e["legs"][0]["pos"]))
        project["changes"].sort(key=lambda change: change["time"])
    return data
