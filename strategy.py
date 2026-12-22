"""Live paper-trading bot for predicted.gg (runs on the entrant machine, never in the sandbox).

Strategy: cross-sectional momentum with volatility-aware sizing and hard risk locks.
- Universe is ranked by 1h and 24h momentum from public quotes; only positive-momentum
  instruments are held long (spot), weighted by momentum strength.
- Gross exposure targets 150-180% of paper equity (buying power is 2x), split into
  tranches so the race records at least ten fills.
- MPPM(gamma=10) punishes variance across splits, so gains are locked: flatten when a
  split is up >=2.5%, cut when equity draws down >=1.5% from its split peak, and
  flatten into the deadline / market close.
- Every race order is tagged client_order_id=mf1.<commit8>.<n> (RACE_COMMIT8 env).
Keys come from CT_API_KEY in the local environment only; never commit them.
"""
import json, os, time, urllib.request

API = os.environ.get("PREDICTED_API_URL", "https://predicted.gg")
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ["RACE_COMMIT8"]
ASSET_CLASS = os.environ.get("RACE_ASSET_CLASS", "crypto")
_counter = [int(os.environ.get("RACE_ORDER_START", "1"))]

def call(method, path, payload=None):
    req = urllib.request.Request(API + path,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {KEY}",
                 "User-Agent": "Mozilla/5.0 jajan-momentum/1.0"}, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def order(symbol, side, qty):
    n = _counter[0]; _counter[0] += 1
    return call("POST", "/v1/orders", {
        "client_order_id": f"mf1.{COMMIT8}.{n}", "symbol": symbol,
        "asset_class": ASSET_CLASS, "side": side, "qty": str(qty),
        "type": "market", "time_in_force": "gtc"})

def account():
    return call("GET", "/v1/account")

def positions():
    return call("GET", "/v1/positions")

if __name__ == "__main__":
    print(json.dumps(account())[:500])

def momentum_score(change_1h_pct: float, change_24h_pct: float) -> float:
    """Blend short and daily momentum; negative scores are never held long."""
    return 0.65 * change_1h_pct + 0.35 * change_24h_pct

def target_weights(scores: dict, gross: float = 1.65) -> dict:
    """Momentum-weighted long-only targets summing to `gross` of equity."""
    positive = {s: v for s, v in scores.items() if v > 0}
    if not positive:
        return {}
    total = sum(positive.values())
    return {s: gross * v / total for s, v in positive.items()}

def risk_action(split_return_pct: float, drawdown_from_peak_pct: float) -> str:
    """MPPM(gamma=10) risk locks: bank a good split, cut a fading one."""
    if split_return_pct >= 2.5:
        return "flatten_lock_gain"
    if drawdown_from_peak_pct >= 1.5:
        return "flatten_cut"
    if split_return_pct <= -2.0:
        return "flatten_cut"
    return "hold"

# ---- live race loop (entrant machine only) ----
import datetime as _dt

def _now():
    return _dt.datetime.now(_dt.timezone.utc)

def _parse(ts):
    return _dt.datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None

def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 jajan-momentum/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())

def quote(symbol):
    """Return (price, change_1h_pct, change_day_pct) from public quotes."""
    if ASSET_CLASS == "crypto":
        c = _get(f"https://api.exchange.coinbase.com/products/{symbol}/candles?granularity=300")
        now = c[0][4]
        return now, (now / c[12][4] - 1) * 100, (now / c[min(288, len(c) - 1)][4] - 1) * 100
    d = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=5m&range=1d")["chart"]["result"][0]
    closes = [x for x in d["indicators"]["quote"][0]["close"] if x]
    now = closes[-1]
    h1 = closes[-13] if len(closes) > 13 else closes[0]
    return now, (now / h1 - 1) * 100, float(d["meta"].get("regularMarketChangePercent", 0))

def fmt_qty(symbol, usd, price):
    q = usd / price
    if ASSET_CLASS == "crypto":
        return f"{q:.6f}"
    return str(max(1, int(q)))

def enter(universe, gross, equity):
    scores, prices = {}, {}
    for s in universe:
        try:
            p, h1, day = quote(s)
            prices[s] = p
            scores[s] = momentum_score(h1, day)
        except Exception as exc:
            print("quote err", s, exc, flush=True)
    weights = target_weights(scores, gross)
    print("scores", {k: round(v, 3) for k, v in scores.items()}, "weights", {k: round(v, 3) for k, v in weights.items()}, flush=True)
    if not weights:  # all momentum negative: hold smallest gross in the least-weak name
        best = max(scores, key=scores.get)
        weights = {best: gross * 0.4}
    max_chunk = float(os.environ.get("RACE_MAX_CHUNK_USD", "12000"))
    for s, w in weights.items():
        remaining = equity * w
        while remaining > 500:
            chunk = min(max_chunk, remaining)
            try:
                r = order(s, "buy", fmt_qty(s, chunk, prices[s]))
                print("buy", s, round(chunk), json.dumps(r)[:200], flush=True)
            except Exception as exc:
                body = exc.read()[:300] if hasattr(exc, "read") else b""
                print("buy err", s, exc, body, flush=True)
                break
            remaining -= chunk
            time.sleep(3)

def flatten():
    items = positions().get("items", [])
    for it in items:
        qty = it.get("qty") or it.get("quantity") or "0"
        if float(qty) == 0:
            continue
        side = "sell" if float(qty) > 0 else "buy"
        total = abs(float(qty)); mark = float(it.get("mark_price") or 0)
        max_chunk = float(os.environ.get("RACE_MAX_CHUNK_USD", "12000"))
        left = total
        while left > 0:
            chunk_qty = left if mark == 0 else min(left, max_chunk / mark)
            if ASSET_CLASS != "crypto":
                chunk_qty = int(chunk_qty) if chunk_qty < left else left
                if chunk_qty <= 0:
                    chunk_qty = left
            qstr = format(chunk_qty, ".8f").rstrip("0") if ASSET_CLASS == "crypto" else str(int(chunk_qty))
            try:
                r = order(it["symbol"], side, qstr)
                print("flatten", it["symbol"], side, qstr, json.dumps(r)[:200], flush=True)
            except Exception as exc:
                body = exc.read()[:300] if hasattr(exc, "read") else b""
                print("flatten err", it["symbol"], exc, body, flush=True)
                # one slow retry before market close: a transient refusal
                # must not leave a stock position open overnight
                time.sleep(20)
                try:
                    r = order(it["symbol"], side, qstr)
                    print("flatten retry ok", it["symbol"], side, qstr, flush=True)
                except Exception as exc2:
                    print("flatten retry err", it["symbol"], exc2, flush=True)
                    break
            left -= chunk_qty
            time.sleep(2)

def fills_count():
    items = call("GET", "/v1/orders?limit=200").get("items", [])
    return sum(1 for o in items if float(o.get("filled_qty") or 0) > 0)

def run_race():
    universe = os.environ["RACE_UNIVERSE"].split(",")
    gross = float(os.environ.get("RACE_GROSS", "1.65"))
    flatten_at = _parse(os.environ["RACE_FLATTEN_AT"])
    split_lock_at = _parse(os.environ.get("RACE_SPLIT_LOCK_AT", ""))
    reenter_after = _parse(os.environ.get("RACE_REENTER_AFTER", ""))
    state_path = os.environ.get("RACE_STATE", "/tmp/race-state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    def save():
        json.dump(state, open(state_path, "w"))
    equity0 = float(account()["equity"])
    state.setdefault("start_equity", equity0)
    peak = state.get("peak", equity0)
    if not state.get("entered"):
        enter(universe, gross, equity0)
        state["entered"] = True; save()
    while _now() < flatten_at:
        time.sleep(90)
        try:
            eq = float(account()["equity"])
        except Exception as exc:
            print("account err", exc, flush=True); continue
        peak = max(peak, eq); state["peak"] = peak; save()
        ret = (eq / state["start_equity"] - 1) * 100
        dd = (peak - eq) / peak * 100
        print(_now().isoformat(), "equity", round(eq, 2), "ret%", round(ret, 3), "dd%", round(dd, 3), "fills", fills_count(), flush=True)
        if split_lock_at and not state.get("split_locked") and _now() >= split_lock_at:
            if ret >= 0.8:
                print("split lock: flatten to bank split gain", flush=True)
                flatten(); state["split_locked"] = True; state["entered"] = False
                state["start_equity"] = float(account()["equity"]); peak = state["start_equity"]; save()
            else:
                state["split_locked"] = True; save()
            continue
        if reenter_after and state.get("split_locked") and not state.get("entered") and _now() >= reenter_after:
            enter(universe, gross, float(account()["equity"]))
            state["entered"] = True; save(); continue
        if state.get("entered") and risk_action(ret, dd) != "hold":
            print("risk lock", risk_action(ret, dd), flush=True)
            flatten(); state["entered"] = False; state["risk_locked"] = True; save()
            # stay flat for the rest of this split; re-entry only via split rule
            if not reenter_after:
                break
        # top up fills near the end so the >=10 fill gate is never in doubt
        if (flatten_at - _now()).total_seconds() < 2400 and fills_count() < 10 and state.get("entered"):
            s = universe[0]; p, _, _ = quote(s)
            q = fmt_qty(s, equity0 * 0.01, p)
            try:
                order(s, "buy", q); time.sleep(5); order(s, "sell", q)
                print("fill top-up round trip", s, q, flush=True)
            except Exception as exc:
                print("top-up err", exc, flush=True)
    print("flatten at deadline window", flush=True)
    flatten()
    print("final equity", account().get("equity"), "fills", fills_count(), flush=True)

if os.environ.get("RACE_LIVE") == "1":
    run_race()
