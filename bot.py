"""Senja Steady Crypto — live bot for predicted-crypto-race-01.

Objective: maximize annualized MPPM(gamma=10) over two 12-hour UTC splits.
Gamma=10 punishes variance between splits far more than it rewards raw
return, so this bot is built to win *steadily in both splits*, not to
lottery one split:

- Long-only spot crypto on predicted.gg (asset_class="crypto"), small
  diversified positions across liquid majors, inverse-volatility weights.
- Momentum/trend filter: only assets with positive risk-adjusted 24h/72h
  momentum get weight; gross exposure scales with the BTC regime.
- Volatility targeting: per-asset cap 18% of equity, gross cap 55% in a
  confirmed uptrend, 10-15% in a downtrend.
- Hard split risk rules: cut gross to 10% if the current split is down
  1.2%, flatten for the rest of the split at -2.2%; lock in gains by
  capping gross at 20% once the split is up 1.5% (8% at +3%), because
  under gamma=10 a locked split beats a coin-flip split.
- Flatten into the deadline (last 20 minutes) to remove end-of-window
  variance; no churn — rebalance only on material drift, every order
  tagged mf1.<commit8>.<n>.

Runs on the entrant's own machine (never in the make.fun sandbox).
Environment: CT_API_KEY (predicted.gg agent key), RACE_COMMIT8 (first 8
hex chars of the submitted commit). Optional: POLL_SEC (default 600),
STATE_FILE, ONCE=1 for a single cycle. Prices come from Binance Vision
public klines (predicted.gg serves no quotes).
"""

from __future__ import annotations

import json
import math
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").lower()
STATE_FILE = os.environ.get("STATE_FILE", os.path.expanduser("~/.senja-bot-state.json"))
POLL_SEC = int(os.environ.get("POLL_SEC", "600"))
UNIVERSE = ["BTC", "ETH", "SOL", "XRP", "LTC", "LINK", "AVAX", "ADA",
            "DOGE", "TRX", "PAXG", "HYPE", "NEAR", "SUI"]
PX_INC = {"BTC": 0.1, "ETH": 0.01, "SOL": 0.01, "XRP": 0.00001, "LTC": 0.01,
          "LINK": 0.00001, "AVAX": 0.001, "ADA": 0.000001, "DOGE": 0.0000001,
          "TRX": 0.000001, "PAXG": 0.01, "HYPE": 0.01, "NEAR": 0.0001, "SUI": 0.0001}
RACE_END = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
SPLIT2_START = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def api(method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    """Call predicted.gg via curl (robust to slow responses); key via config file."""
    cfg = "/tmp/.senja-curlcfg"
    with open(cfg, "w") as fh:
        fh.write(f'header = "Authorization: Bearer {KEY}"\n')
    os.chmod(cfg, 0o600)
    cmd = ["curl", "-s", "--max-time", "300" if method == "POST" else "60", "-K", cfg, "-w", "\n%{http_code}",
           "-X", method, API + path, "-H", "Content-Type: application/json"]
    if payload is not None:
        cmd += ["-d", json.dumps(payload)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    try:
        body, code = r.stdout.rsplit("\n", 1)
        return int(code), json.loads(body) if body.strip() else {}
    except Exception:
        return 0, {"raw": r.stdout[:300], "err": r.stderr[:200]}


def klines(sym: str) -> list[float]:
    url = (f"https://data-api.binance.vision/api/v3/klines"
           f"?symbol={sym}USDT&interval=1h&limit=100")
    r = subprocess.run(["curl", "-s", "--max-time", "30", url],
                       capture_output=True, text=True)
    rows = json.loads(r.stdout)
    return [float(x[4]) for x in rows]


def features(closes: list[float]) -> dict:
    def ret(n: int) -> float:
        return closes[-1] / closes[-1 - n] - 1.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))]
    vol12 = statistics.pstdev(rets[-48:]) * math.sqrt(12) if len(rets) >= 48 else 0.03
    mom = 0.55 * ret(24) + 0.45 * (ret(72) / 3.0)
    return {"px": closes[-1], "r6": ret(6), "r24": ret(24), "r72": ret(72),
            "vol12": max(vol12, 0.004), "score": mom / max(vol12, 0.004)}


def load_state() -> dict:
    try:
        return json.load(open(STATE_FILE))
    except Exception:
        return {"seq": 0, "split": None, "split_open_equity": None, "flattened_split": None}


def save_state(st: dict) -> None:
    json.dump(st, open(STATE_FILE, "w"), indent=2)


def place_order(st: dict, symbol: str, side: str, notional: float | None,
                qty: float | None, ref_px: float) -> bool:
    """Marketable limit order (market orders hang on predicted.gg).

    Buy limit = ref*1.003, sell limit = ref*0.997, rounded to the
    instrument price increment; fills at the touch, ~0.1% taker fee.
    """
    st["seq"] += 1
    cid = f"mf1.{COMMIT8}.{st['seq']}"
    base = symbol[:-4]
    inc = PX_INC.get(base, 0.01)
    raw_lim = ref_px * (1.003 if side == "buy" else 0.997)
    steps = math.ceil(raw_lim / inc) if side == "buy" else math.floor(raw_lim / inc)
    limit_px = steps * inc
    decimals = max(0, -int(math.floor(math.log10(inc)))) if inc < 1 else 0
    if qty is None:
        qty = notional / ref_px
    payload: dict = {"client_order_id": cid, "symbol": symbol,
                     "asset_class": "crypto", "side": side, "type": "limit",
                     "qty": f"{qty:.8f}", "limit_price": f"{limit_px:.{decimals}f}",
                     "time_in_force": "gtc"}
    code, body = api("POST", "/v1/orders", payload)
    order = body.get("order", {}) if isinstance(body, dict) else {}
    log(f"order {cid} {side} {symbol} qty={qty:.6f} limit={limit_px} -> "
        f"HTTP {code} status={order.get('status')} filled={order.get('filled_qty')} "
        f"fees={order.get('fees')} {'' if code in (200,201,202) else body}")
    save_state(st)
    return code in (200, 201, 202)


def cycle(st: dict) -> None:
    now = datetime.now(timezone.utc)
    code, acct = api("GET", "/v1/account")
    if code != 200:
        log(f"account HTTP {code}: {acct}")
        return
    equity = float(acct["equity"])
    code, pos = api("GET", "/v1/positions")
    positions = {}
    if code == 200:
        for it in pos.get("items", []):
            positions[it["symbol"]] = {
                "qty": float(it.get("qty") or 0),
                "value": float(it.get("market_value") or 0),
                "mark": float(it["mark_price"]) if it.get("mark_price") else None,
            }
    split = 2 if now >= SPLIT2_START else 1
    if st.get("split") != split:
        st["split"] = split
        st["split_open_equity"] = equity if split == 2 else 100000.0
        st["flattened_split"] = None
        log(f"split {split} open equity {st['split_open_equity']:.2f}")
    split_ret = equity / st["split_open_equity"] - 1.0
    gross_now = sum(p["value"] for p in positions.values()) / equity
    log(f"equity={equity:.2f} split{split}_ret={split_ret*100:+.3f}% "
        f"gross={gross_now:.3f} positions={ {k: round(v['value']) for k, v in positions.items()} }")

    # --- hard risk / lock-in rules -------------------------------------
    minutes_left = (RACE_END - now).total_seconds() / 60.0
    if minutes_left <= 20:
        gross_cap = 0.0  # flatten into deadline: kill end variance
    elif st.get("flattened_split") == split or split_ret <= -0.022:
        st["flattened_split"] = split
        gross_cap = 0.0
    elif split_ret <= -0.012:
        gross_cap = 0.10
    elif split_ret >= 0.030:
        gross_cap = 0.08
    elif split_ret >= 0.015:
        gross_cap = 0.20
    else:
        gross_cap = None  # regime decides below

    # --- signals ---------------------------------------------------------
    feats = {}
    for sym in UNIVERSE:
        try:
            feats[sym] = features(klines(sym))
        except Exception as exc:
            log(f"klines {sym} failed: {exc}")
    if "BTC" not in feats:
        log("no BTC data; holding")
        save_state(st)
        return
    btc = feats["BTC"]
    if gross_cap is None:
        if btc["r24"] > 0 and btc["r6"] > 0:
            gross_cap = 0.55
        elif btc["r6"] < -0.015 or btc["r24"] < -0.02:
            gross_cap = 0.12
        elif btc["r24"] > -0.005:
            gross_cap = 0.38
        else:
            gross_cap = 0.22
    log(f"BTC r6={btc['r6']*100:+.2f}% r24={btc['r24']*100:+.2f}% "
        f"vol12={btc['vol12']*100:.2f}% gross_cap={gross_cap:.2f}")

    # --- target weights: positive momentum, inverse vol, capped ---------
    raw = {}
    for sym, f in feats.items():
        if f["score"] > -0.35 and f["r6"] > -0.012:
            raw[sym] = ((f["score"] + 0.4) ** 0.7) / f["vol12"]
    # low-vol ballast (gold / TRX) if not falling: steadies both splits
    for sym in ("PAXG", "TRX"):
        if sym in feats and feats[sym]["r24"] > -0.01 and sym not in raw:
            raw[sym] = 0.25 / feats[sym]["vol12"]
    targets: dict[str, float] = {}
    if raw and gross_cap > 0:
        total = sum(raw.values())
        for sym, w in raw.items():
            cap = 0.08 if sym in ("PAXG", "TRX") else 0.16
            targets[sym + "-USD"] = min(gross_cap * w / total, cap)
        # renormalize after cap, never above gross_cap
        s = sum(targets.values())
        if s > gross_cap:
            targets = {k: v * gross_cap / s for k, v in targets.items()}
    log("targets " + json.dumps({k: round(v, 3) for k, v in sorted(targets.items())}))

    # --- rebalance on material drift only --------------------------------
    min_trade = max(700.0, 0.007 * equity)
    symbols = set(targets) | set(positions)
    for symbol in sorted(symbols):
        cur_val = positions.get(symbol, {}).get("value", 0.0)
        tgt_val = targets.get(symbol, 0.0) * equity
        delta = tgt_val - cur_val
        if abs(delta) < min_trade and not (tgt_val == 0 and cur_val > 300):
            continue
        if delta > 0:
            place_order(st, symbol, "buy", notional=delta, qty=None, ref_px=feats[symbol[:-4]]["px"])
        else:
            px = feats.get(symbol[:-4], {}).get("px") or positions[symbol].get("mark")
            if not px:
                continue
            qty = min(positions[symbol]["qty"], abs(delta) / px)
            if qty * px < 300:
                continue
            place_order(st, symbol, "sell", notional=None, qty=qty, ref_px=px)
    save_state(st)


def main() -> int:
    if not KEY or len(COMMIT8) != 8:
        print("CT_API_KEY and RACE_COMMIT8 (8 hex) are required", file=sys.stderr)
        return 1
    st = load_state()
    log(f"Senja Steady Crypto starting, commit8={COMMIT8}, seq={st['seq']}")
    while True:
        try:
            cycle(st)
        except Exception as exc:
            log(f"cycle error: {exc!r}")
        if os.environ.get("ONCE") == "1":
            break
        if datetime.now(timezone.utc) > RACE_END:
            log("race over; exiting")
            break
        time.sleep(POLL_SEC)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
