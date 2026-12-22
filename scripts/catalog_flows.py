#!/usr/bin/env python3
"""Collect the extended local catalog's DefiLlama observations, outside the nine-token snapshot."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "catalog-metrics"
RAW = DATA / "raw" / "flows"
UTC = dt.timezone.utc
KINDS = {"fees": "dailyFees", "revenue": "dailyRevenue", "holders": "dailyHoldersRevenue"}
# Match protocols by DefiLlama ID, not ticker. In particular, the GMX parent
# also aggregates GT on Solana and the Sky parent includes third-party vaults.
PROTOCOLS = {
    "SKY": ("sky-lending", "118"),
    "CLANKER": ("clanker", "5446"),
    "COW": ("cowswap", "2643"),
    "EDGE": ("edgex", "parent#edgex"),
    "FLUID": ("fluid", "parent#fluid"),
    "FOR": ("fortube", "163"),
    "GMX": ("gmx-evm", "3365"),
    "JTO": ("jito-dao", "6571"),
    "KNC": ("kyberswap", "parent#kyberswap"),
    "LDO": ("lido", "parent#lido"),
    "LINK": ("chainlink", "parent#chainlink"),
    "MKR": ("sky-lending", "118"),
    "ORCA": ("orca", "parent#orca"),
    "REZ": ("renzo", "3933"),
    "SDEX": ("smardex-amm", "2695"),
    "TREE": ("treehouse-protocol", "5131"),
}
# The authority changed at 12:00:23 UTC (block 20,770,191). The daily feed
# cannot split that UTC day. Omit it for both tickers and keep the raw record.
MIGRATION = "2024-09-17"
NOTES = {
    "SKY": ("Sky Lending 的稳定费、清算和兑换等收入扣除储蓄利息。自 2024-09-18 起单列，切换日未拆分。",
            "mixed", "上游合计含 SKY 买回与质押奖励。核对买回金额请看实际支付的 USDS。"),
    "MKR": ("沿用同一借贷协议截至 2024-09-16 的历史数据。2024-09-17 切换执行合约，此后收入归入 SKY。",
            "unknown", "旧版 MKR 路径只计用于买入的 DAI，另付的做市资金单列。"),
    "CLANKER": ("Clanker 在发币池手续费等项目中留存的份额。",
                "buyback", "按上游归类统计回购钱包收币。单笔交易的协议授权仍需另核。"),
    "COW": ("CoW DAO 从协议费、合作方和 MEV Blocker 取得的份额。",
            "unknown", "上游不计持币人分配。回购后用于求解器奖励的资金另查交易记录。"),
    "EDGE": ("edgeX 两版永续合约交易费扣除推荐分成后的留存。",
             "buyback", "上游列为 EDGE 回购，销毁地址的转入另查。"),
    "FLUID": ("Fluid 借贷、保险库及交易业务留存的利息与手续费。",
              "buyback", "上游统计金库回购，具体路径只覆盖能核实的成交。"),
    "FOR": ("ForTube 暂缺可核对的日度手续费和收入序列。", "unknown", "历史公告和转账单列，缺连续买回金额。"),
    "GMX": ("GMX V2 的 EVM 市场收入，不含旧版及使用 GT 的 Solana 市场。",
            "allocation", "按相关费用的 27% 计算买回分配额，实际交付另查。"),
    "JTO": ("采用 Jito DAO 实收口径，含质押池、拦截器、Tip Router、BAM 及 JTX 费用分成。",
            "buyback", "只含 JTX 平台分成换入的 JTO，不涵盖 CSD 采购计划。"),
    "KNC": ("KyberSwap 聚合器及 Classic、Elastic 的协议留存和治理分配。",
            "action", "治理奖励要求质押和投票，旧 KNC 的历史销毁另列。"),
    "LDO": ("Lido 质押服务中归 DAO 的费用及借贷业务收入。",
            "buyback", "上游跟踪 DAO 的 LDO 积累计划。预算或跳过的执行不作成交。"),
    "LINK": ("按转入 Chainlink Reserve 的 LINK 估值统计，范围限于储备入账。",
             "reserve", "上游回购与收入字段可能记录同一笔储备入账，不能相加。"),
    "ORCA": ("Orca 交易费中的金库及气候基金份额。",
             "allocation", "按费用分配规则计算供 xORCA 使用的采购预算。"),
    "REZ": ("Renzo 质押、再质押、保险库及即时赎回业务留存。",
            "buyback", "统计通过 CoW 买回的 REZ，后续销毁和质押分配另列。"),
    "SDEX": ("SmarDex AMM 的交易费分成，不含借贷业务。",
             "mixed", "以太坊部分归质押池，其他链为回购销毁分配额。"),
    "TREE": ("Treehouse 在 tETH、tAVAX 收益及快速赎回中留存的费用。",
             "buyback", "按以太坊回购钱包的 TREE 入账统计，购买时间可能不同。"),
}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data if isinstance(data, bytes) else json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())
    tmp.replace(path)


def parse(body, slug, protocol_id, cutoff):
    d = json.loads(body)
    if d.get("slug") != slug or str(d.get("defillamaId")) != protocol_id:
        raise ValueError("协议标识与预期不符")
    values = {}
    for stamp, value in d["totalDataChart"]:
        if type(stamp) not in (float, int) or stamp % 86400 != 0:
            raise ValueError("日序列时间无效")
        day = dt.datetime.fromtimestamp(stamp, UTC).date().isoformat()
        if day > cutoff or value is None:
            continue
        if type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError("日序列金额无效")
        if day in values and values[day] != value:
            raise ValueError("同一天出现多个不同金额")
        values[day] = value
    if not values:
        raise ValueError("缺少完整 UTC 日数据")
    return values


def fetch(url):
    for attempt in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    url, headers={"User-Agent": "LocalTokenResearch/1.0"}), timeout=35) as response:
                return response.read(), 200
        except urllib.error.HTTPError as e:
            if e.code == 400 and "/fortube?" in url:
                body = e.read()
                if b"Fees for fortube not found" in body:
                    return body, 400
                raise
            if attempt or e.code not in (429, 500, 502, 503, 504):
                raise
            time.sleep(60 if e.code == 429 else 2)
        except (urllib.error.URLError, TimeoutError):
            if attempt:
                raise
            time.sleep(2)


def source(job, cutoff, offline):
    (slug, pid), kind = job
    url = f"https://api.llama.fi/summary/fees/{slug}?dataType={KINDS[kind]}"
    manifest = RAW / f"{slug}-{kind}.json"
    meta = {"kind": kind, "provider": "DefiLlama", "url": url, "protocol_id": pid, "slug": slug}
    prior = json.loads(manifest.read_text()) if manifest.exists() else {}
    old_values = {}
    if prior.get("url") != url:
        prior = {}
    if prior:
        body = (ROOT / "web" / prior["response_path"]).read_bytes()
        if hashlib.sha256(body).hexdigest() != prior["sha256"]:
            raise ValueError(f"{slug} 原始响应哈希不符")
        if prior["status"] != "unsupported":
            old_values = parse(body, slug, pid, cutoff)
    if offline:
        return old_values, {**meta, **prior, "status": ("cached" if old_values else prior.get("status", "missing"))}
    try:
        body, code = fetch(url)
        retrieved = dt.datetime.now(UTC).isoformat()
        values = parse(body, slug, pid, cutoff) if code == 200 else {}
        if old_values.keys() - values.keys():
            raise ValueError("历史范围缩短，保留此前响应")
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        return old_values, {**meta, **prior, "status": "cached" if old_values else "missing",
                            "refresh_error": str(exc), "attempted_at": dt.datetime.now(UTC).isoformat()}
    sha = hashlib.sha256(body).hexdigest()
    path = RAW / (sha + (".json" if code == 200 else ".txt"))
    if not path.exists():
        write(path, body)
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError(f"{slug} 归档不符")
    meta.update(sha256=sha, stored_sha256=sha, response_path="../" + path.relative_to(ROOT).as_posix(),
                retrieved_at=retrieved, status="fresh" if code == 200 else "unsupported", http_status=code)
    write(manifest, meta)
    return values, meta


def project(ticker, collected):
    note, scope, holders_note = NOTES[ticker]
    sources, charts = [], {}
    for kind in KINDS:
        values, meta = collected[PROTOCOLS[ticker], kind]
        if ticker == "MKR":
            values = {day: v for day, v in values.items() if day < MIGRATION}
        if ticker == "SKY":
            values = {day: v for day, v in values.items() if day > MIGRATION}
        charts[kind] = values
        sources.append({**meta, "note": holders_note if kind == "holders" else note,
                        "latest_observation": max(values, default=None),
                        "first_observation": min(values, default=None)})
    days = sorted(set().union(*charts.values()))
    history = [{"date": day, **{k: chart.get(day) for k, chart in charts.items()}} for day in days]
    return {"history": history, "sources": sources, "note": note,
            "holders_scope": scope, "holders_note": holders_note}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="重读归档，不改动源抓取时间")
    args = parser.parse_args()
    dashboard = json.loads((ROOT / "data/dashboard-lite.json").read_text())
    yesterday = dt.datetime.now(UTC).date() - dt.timedelta(days=1)
    cutoff = min(yesterday.isoformat(), dashboard["completed_day_cutoff_utc"])
    jobs = [(protocol, k) for protocol in dict.fromkeys(PROTOCOLS.values()) for k in KINDS]
    with ThreadPoolExecutor(max_workers=4) as workers:
        collected = dict(zip(jobs, workers.map(lambda job: source(job, cutoff, args.offline), jobs)))
    result = {ticker: project(ticker, collected) for ticker in PROTOCOLS}
    write(DATA / "flows.json", result)
    problems = {m["url"]: m.get("refresh_error", "missing") for _, m in collected.values()
                if m.get("refresh_error") or m["status"] == "missing"}
    print(json.dumps({"cutoff": cutoff, "projects": len(result), "queries": len(jobs),
                      "unsupported": sorted(set(m["slug"] for _, m in collected.values() if m["status"] == "unsupported")),
                      "errors": problems}, ensure_ascii=False))
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
