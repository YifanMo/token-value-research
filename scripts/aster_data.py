"""ASTER's BSC supply, tagged reserve burns and public spot-fill audit.

Cash buybacks, staking distributions, and burns of locked reserves are distinct.
Only registered issuer transactions are tagged as protocol reserve burns.
"""
import datetime as dt
from decimal import Decimal, InvalidOperation
import re

UTC = dt.timezone.utc
TOKEN = "0x000ae314e2a2172a039b26378814c252734f556a"
DEAD = "0x000000000000000000000000000000000000dead"
TEAM = "0x59d851621827dc1dd9e74d13b36d6de1abc03b19"
# The public spot index uses the issuer's checksum spelling as an account key.
# Lowercasing this request can return privacy metadata without any fills.
BUYBACK = "0xa0edBaBcb48034e368de286b49F9603C7AfA1b60"
SPOT_RPC = "https://tapi.asterdex.com/info"
RPCS = ["https://bsc-dataseed.bnbchain.org", "https://bsc-dataseed1.bnbchain.org", "https://bsc-dataseed2.bnbchain.org"]
BLOCK = "rpc-aster-block"
SUPPLY = "rpc-aster-supply"
TRANSACTIONS = "rpc-aster-reserve-transactions"
BLOCKS = "rpc-aster-reserve-blocks"
TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
HASH = re.compile(r"0x[0-9a-fA-F]{64}\Z")


def endpoints(key):
    return RPCS if key in [BLOCK, SUPPLY, TRANSACTIONS, BLOCKS] else [SPOT_RPC] if key.startswith("aster-fills-") else []


def results(raw):
    values = {}
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict):
            return {}
        key = row.get("id")
        if key in values or row.get("error") or row.get("result") is None:
            return {}
        values[key] = row["result"]
    return values


def valid_response(key, raw, payload):
    if key.startswith("aster-fills-"):
        try:
            value = raw["result"]
            start, end = payload["params"][2:4]
            if value["address"].lower() != BUYBACK.lower() or not isinstance(value["fills"], list):
                return False
            for fill in value["fills"]:
                if not start <= int(fill["time"]) <= end:
                    return False
                if fill["symbol"] == "ASTERUSDT" and fill["side"] == "BUY":
                    price, qty = Decimal(str(fill["price"])), Decimal(str(fill["qty"]))
                    if not price.is_finite() or not qty.is_finite() or price <= 0 or qty <= 0:
                        return False
            return True
        except (KeyError, TypeError, ValueError, InvalidOperation):
            return False
    value = results(raw)
    try:
        return bool(isinstance(payload, list) and payload and all(row["id"] in value for row in payload)
                    and int(value.get("chain-id", "0x0"), 16) == 56)
    except (TypeError, ValueError):
        return False


def job(key, payload, url=None):
    return key, url or RPCS[0], payload


def call(identifier, method, params):
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}


def chain_id():
    return call("chain-id", "eth_chainId", [])


def block_job():
    return job(BLOCK, [chain_id(), call("block", "eth_getBlockByNumber", ["latest", False])])


def supply_job(raw, url=None):
    block = results(raw.get(BLOCK, [])).get("block")
    if not isinstance(block, dict) or not HASH.fullmatch(block.get("hash", "")):
        return None
    number = block["number"]
    payload = [chain_id(), call("supply-block", "eth_getBlockByNumber", [number, False]),
               call("code", "eth_getCode", [TOKEN, number]),
               call("total", "eth_call", [{"to": TOKEN, "data": "0x18160ddd"}, number]),
               call("decimals", "eth_call", [{"to": TOKEN, "data": "0x313ce567"}, number])]
    for label, address in [("dead", DEAD), ("team", TEAM)]:
        payload.append(call(label, "eth_call", [{"to": TOKEN, "data": "0x70a08231" + address[2:].rjust(64, "0")}, number]))
    return job(SUPPLY, payload, url)


def transaction_job(registry):
    hashes = sorted({row["transaction_hash"].lower() for row in registry.get("records", [])})
    payload = [chain_id()]
    for value in hashes:
        payload += [call("tx-" + value, "eth_getTransactionByHash", [value]),
                    call("receipt-" + value, "eth_getTransactionReceipt", [value])]
    return job(TRANSACTIONS, payload) if hashes else None


def blocks_job(raw):
    proofs = results(raw.get(TRANSACTIONS, []))
    hashes = sorted({row["blockHash"].lower() for key, row in proofs.items() if key.startswith("tx-") and isinstance(row, dict)})
    return job(BLOCKS, [chain_id()] + [call("block-" + h, "eth_getBlockByHash", [h, False]) for h in hashes]) if hashes else None


def compile_sources(raw, metadata, registry, cutoff):
    """No missing-day zero fill and no claim to a complete burn ledger."""
    sources = [{"source_key": key, "kind": "reserve_burn_proof" if key in [TRANSACTIONS, BLOCKS] else "token_supply",
                "role": "rpc_proof", **meta} for key, meta in metadata.items() if key in endpoints_keys()]
    supply = None
    anchor = results(raw.get(BLOCK, [])).get("block")
    values = results(raw.get(SUPPLY, []))
    try:
        pinned = values["supply-block"]
        if not isinstance(anchor, dict) or pinned["hash"] != anchor["hash"] or pinned["number"] != anchor["number"]:
            raise ValueError("supply_pin_mismatch")
        if values["code"] in ["0x", "0x0"] or int(values["decimals"], 16) != 18:
            raise ValueError("wrong_token_code_or_decimals")
        total, dead, team = [int(values[key], 16) for key in ["total", "dead", "team"]]
        if total < dead or total != 8_000_000_000 * 10 ** 18:
            raise ValueError("unexpected_contract_supply")
        unit = Decimal(10) ** 18
        supply = {"tokens": float(Decimal(total)/unit), "exact_tokens": str(Decimal(total)/unit),
                  "raw_amount": str(total), "decimals": 18, "dead_tokens": float(Decimal(dead)/unit),
                  "dead_exact_tokens": str(Decimal(dead)/unit), "economic_supply_net_dead": float(Decimal(total-dead)/unit),
                  "team_source_balance": float(Decimal(team)/unit), "block_number": int(pinned["number"], 16),
                  "block_hash": pinned["hash"], "observed_at": dt.datetime.fromtimestamp(int(pinned["timestamp"],16),UTC).isoformat(),
                  "contract": TOKEN, "chain": "BSC", **metadata.get(SUPPLY, {}),
                  "note": "合约totalSupply为8B；转dead不改该字段。扣dead的经济供应参考和全部dead余额不等于协议回购销毁台账。"}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        pass
    proofs, blocks = results(raw.get(TRANSACTIONS, [])), results(raw.get(BLOCKS, []))
    records, issues = [], []
    for event in registry.get("records", []):
        tx_hash = event["transaction_hash"].lower()
        try:
            tx, receipt = proofs["tx-"+tx_hash], proofs["receipt-"+tx_hash]
            if tx["hash"].lower() != tx_hash or receipt["transactionHash"].lower() != tx_hash or int(receipt["status"],16) != 1:
                raise ValueError("unsuccessful_or_mismatched_transaction")
            block_hash = receipt["blockHash"].lower(); block = blocks["block-"+block_hash]
            if tx["blockHash"].lower() != block_hash or block["hash"].lower() != block_hash or tx["blockNumber"] != receipt["blockNumber"] or block["number"] != receipt["blockNumber"]:
                raise ValueError("block_mismatch")
            logs = [log for log in receipt["logs"] if log.get("address", "").lower() == TOKEN
                    and len(log.get("topics", [])) == 3 and log["topics"][0].lower() == TRANSFER
                    and ("0x"+log["topics"][1][-40:]).lower() == event.get("from_address", TEAM).lower()
                    and ("0x"+log["topics"][2][-40:]).lower() == DEAD and not log.get("removed")]
            if not logs:
                raise ValueError("tagged_reserve_to_dead_transfer_missing")
            when = dt.datetime.fromtimestamp(int(block["timestamp"],16),UTC)
            if when.date().isoformat() > cutoff:
                continue
            for log in logs:
                amount = int(log["data"],16)
                if amount <= 0:
                    raise ValueError("nonpositive_burn")
                tokens = Decimal(amount)/Decimal(10)**18
                records.append({**event, "date": when.date().isoformat(), "utc_time": when.isoformat(),
                                "tokens": float(tokens), "exact_tokens": str(tokens), "raw_amount": str(amount),
                                "verified": True, "status": "verified", "tx_url": "https://bscscan.com/tx/"+tx_hash,
                                "log_index": int(log["logIndex"],16), "block_number": int(block["number"],16),
                                "block_hash": block_hash, "usd": None, "proof_source_keys": [TRANSACTIONS, BLOCKS]})
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError) as error:
            issues.append({"transaction_hash": tx_hash, "reason": str(error)})
    return {"onchain_supply": supply, "data_sources": sources,
            "passive_burns": {"records": sorted(records,key=lambda r:(r["date"],r["log_index"])),
                              "complete": False, "cutoff_utc": cutoff, "sources": [s for s in sources if s["kind"]=="reserve_burn_proof"],
                              "label": "已核储备销毁（部分记录）", "issues": issues,
                              "note": "仅核已登记官方样本；不是完整日台账。储备销毁减少未来稀释，不再次从流通量扣除，也不加回市场回购支出。"}}


def endpoints_keys():
    return [BLOCK, SUPPLY, TRANSACTIONS, BLOCKS]


def fills_job(start_ms, end_ms):
    return (f"aster-fills-{start_ms}-{end_ms}", SPOT_RPC,
            {"id": 1, "jsonrpc": "2.0", "method": "aster_spotUserFills",
             "params": [BUYBACK, "ASTERUSDT", start_ms, end_ms, "latest"]})


def fill_totals(raw):
    fills = raw["result"]["fills"]
    total, quantity, count = Decimal(0), Decimal(0), 0
    for fill in fills:
        if fill["symbol"] == "ASTERUSDT" and fill["side"] == "BUY":
            qty, price = Decimal(str(fill["qty"])), Decimal(str(fill["price"]))
            total += qty*price; quantity += qty; count += 1
    return total, quantity, count
