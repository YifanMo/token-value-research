#!/usr/bin/env python3
"""Recompute local catalogue projections from reviewed disclosures.

Dates are UTC calendar days (as_of, as_of + N]. Only the named component
is measured. Evidence is frozen: a recalculation never renews its timestamp
or accepts a policy change without a new review.
"""
import argparse
import calendar
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'catalog-metrics'
WINDOWS = (30, 90, 365)


def read(path):
    return json.loads(path.read_bytes())


def check_sources(evidence):
    """Check the original captures, stored as inert text even for HTML sources."""
    for name, src in evidence.items():
        path = (ROOT / 'web' / src['response_path']).resolve()
        digest = src['sha256']
        if (path != OUT / 'raw' / ('supply-' + digest + '.txt')
                or not path.stat().st_size
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest
                or not datetime.fromisoformat(src['retrieved_at']).tzinfo):
            raise ValueError(f'供应依据校验失败 {name}')


def linear(first, last, amount, start, end):
    """An even daily model between dated endpoints. No extension past last."""
    left = max(start, date.fromisoformat(first))
    right = min(end, date.fromisoformat(last))
    duration = (date.fromisoformat(last) - date.fromisoformat(first)).days
    return amount * max(0, (right - left).days) / duration


def edge(start, end):
    # The four mutually exclusive issuer allocations cover 65% of initial supply.
    # The remaining 35% includes LP tokens and is outside this calculation.
    return (linear('2027-03-31', '2029-03-31', 100_000_000, start, end)
            + linear('2027-09-30', '2029-09-30', 300_000_000, start, end)
            + linear('2028-03-31', '2030-03-31', 250_000_000, start, end))


def renzo(start, end):
    # 24 instalments AFTER the 1-year cliff. The 30th is an anniversary
    # convention, not a claimed exact transfer date.
    events = []
    for month in range(24):
        year, m = divmod(4 + month, 12)  # 2025-05 through 2027-04
        events.append(date(2025 + year, m+1, min(30, calendar.monthrange(2025 + year, m+1)[1])))
    return 2_000_000_000 * sum(start < d <= end for d in events) / 24


def sdex(start, end):
    # Rewards drawn from the original supply. Annual budgets are not daily
    # payments. Allocate proportionately within calendar years for this model.
    budgets = {2026: 234_375_000, 2027: 117_187_500, 2028: 58_593_750,
               2029: 29_296_875, 2030: 14_648_437.5, 2031: 7_324_218.8, 2032: 7_324_218.8}
    if start < date(2025, 12, 31) or end > date(2032, 12, 31):
        return None
    return sum(linear(f'{y-1}-12-31', f'{y}-12-31', amount, start, end)
               for y, amount in budgets.items())


def lock_expiry(start, end):
    # Lido gives an end date, not a cash distribution or sale date.
    maturity = date(2027, 1, 1)
    return 48_900_000 if start < maturity <= end else None


def build(anchor, evidence):
    result = {}

    def add(ticker, label, note, refs, compute=None, reference=None):
        srcs = []
        for ref in refs.split():
            src = evidence[ref]
            srcs.append(dict(src, stored_sha256=src['sha256'], status='archived',
                             provider=urlsplit(src['url']).hostname))
        if reference:
            # Live link only. Do not invent a fetch date or hash for a cross-reference.
            title = 'SKY 发行说明' if ticker == 'SKY' else 'TIP 12 社区奖励额度与归属说明'
            srcs.append(dict(kind='supply', title=title, url=reference,
                             provider=urlsplit(reference).hostname, status='reference'))
        values = [compute(anchor, anchor + timedelta(days=n)) if compute else None for n in WINDOWS]
        result[ticker] = dict(as_of=anchor.isoformat(), start=(anchor+timedelta(days=1)).isoformat(),
                              end=(anchor+timedelta(days=365)).isoformat(),
                              tokens_30=values[0], tokens_90=values[1], tokens=values[2],
                              label=label, note=note, sources=srcs)

    def zero(start, end):
        return 0

    add('SKY', '新增发行', '按已停发的政策，常规新增发行量为 0。旧 MKR 兑换、库存分发和回购后发放的奖励另计。',
        'SKY_SECONDARY SKY_GIT', zero, 'https://sky.money/blog/understanding-the-sky-token')
    add('CLANKER', '新增铸币', 'Base 主合约在部署时铸造 100 万枚，未开放后续铸币入口。这里只统计新铸币，未覆盖库存流转。',
        'CLANKER_CONTRACT', zero)
    add('COW', '按周结算', '求解器奖励按周结算，预算和协议收入、报价等有关。尚无可复核的未来固定发放总量。', 'COW')
    add('EDGE', '线性归属估算', '以 2026-03-31 为发行日。基金会和生态各 5%，未来储备 30%，团队及投资人 25%，分别锁定 12、12、18、24 个月，再各按 24 个月逐日线性估算。四个地址为多签代理，实际转出另核。未计流动性伙伴的空投锁仓。',
        'EDGE EDGE_DATE EDGE_FOUNDATION EDGE_ECO EDGE_RESERVE EDGE_TEAM', edge)
    add('FLUID', 'AGI3 锁仓', '仅统计已执行的 IGP-137 中 500 万枚合作份额。该批约定至少锁至 2030 年，其他奖励或储备释放待核。',
        'FLUID', lambda a, b: 0 if b < date(2030, 1, 1) else None)
    add('FOR', '新增铸币', '以太坊主合约在部署时铸造 10 亿枚，未开放后续铸币入口。原有储备分发未计入。',
        'FOR_CONTRACT', zero)
    add('GMX', '按归属进度', '流通增加取决于实际归属进度，esGMX 的兑换时间和数量未确定。', 'GMX')
    add('JTO', '首轮投资人', '仅统计发行时投资人的 162,142,857 枚。自 2023-12-07 起三年归属，首年锁定，原排期已结束。后续员工奖励与 DAO 分发未计。',
        'JTO JTO_XBRL', lambda a, b: 0 if a >= date(2026, 12, 7) else None)
    add('KNC', '初始归属', '创始人、顾问及早期投资人原排期已于 2019 年完成。生态基金库存和未来治理决定的发行未计。',
        'KNC', lambda a, b: 0 if a >= date(2019, 12, 31) else None)
    add('LDO', '锁定到期', '官方持币者页面列出约 4,890 万枚锁至 2027-01-01。这里只记锁定期限，实际释放与流通变化待核。另行披露的贡献者奖励延续至 2028 年，未叠加。',
        'LDO_HUB LDO', lock_expiry)
    add('LINK', '年速率估算', '按 Chainlink 公布的年释放率 7% 和总量 10 亿枚折算，短窗口按天分摊。属于库存释放情景，实际批次时间未定。',
        'LINK', lambda a, b: 70_000_000 * (b-a).days / 365)
    add('MKR', '旧币迁移', '旧 MKR 由持有人自主兑换为 SKY，缺少固定的未来兑换量。迁移与 SKY 供应分开记录。', 'SKY_GIT')
    add('ORCA', '金库待核', '官方列出社区金库和费用金库，拨款取决于后续安排。尚无可复核的全年释放表。', 'ORCA_TREASURY')
    add('REZ', '贡献者估算', '核心贡献者占 100 亿枚的 20%。以 2024-04-30 为起点，锁一年后按 24 期等额估算，模型日期为 2025 年 5 月至 2027 年 4 月每月 30 日（不足取月末）。不含其他份额。',
        'REZ REZ_DATE', renzo)
    add('SDEX', '奖励预算估算', '按官方每年奖励预算折算，跨年分别按各自然年天数分摊。奖励来自已有库存，实际分配可调整。',
        'SDEX', sdex)
    add('TREE', '社区奖励估算', '按官方 TIP 12 列出的社区奖励 2 亿枚，以 2025-07-29 至 2029-07-29 为期逐日线性估算。仅统计预算归属，不含团队、投资人等份额，也未重复叠加具体奖励提案。',
        'TREE_SCHEDULE TREE_MODEL',
        lambda a, b: linear('2025-07-29', '2029-07-29', 200_000_000, a, b),
        'https://governance.treehouse.finance/t/tip-12-supporting-ecosystem-growth-through-community-rewards/40')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--as-of', type=date.fromisoformat)
    args = parser.parse_args()
    anchor = args.as_of or date.fromisoformat(read(ROOT / 'data/dashboard-lite.json')['as_of'])
    evidence = read(OUT / 'supply-evidence.json')
    check_sources(evidence)
    result = build(anchor, evidence)
    dest = OUT / 'supply.json'
    tmp = dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    tmp.replace(dest)
    print('供应参考', anchor, len(result), '个项目，核验归档', len(evidence), '份')


if __name__ == '__main__':
    main()
