"""Harbor Perp Lock - predicted-perps-week-01 live bot (stdlib only).

Strategy, fixed by the pre-entry gate (200 days of Hyperliquid hourly
candles, 193 rolling 7-day windows): wait for the strongest 4-hour
momentum among BTC/ETH/SOL perpetuals to reach 1%, take that direction
(long or short) at 60% of equity notional in six 10% slices, then lock:
take profit at +0.35% equity, stop at -0.80%, trail once +0.20% is seen
(give back at most 0.10%). One trade only; after flattening the bot
stays flat so gamma=10 variance penalty cannot eat the locked gain.
Gate numbers: P(MPPM>0)=59.6%, median MPPM 0.163, P(MPPM>0.30)=21.8%.
Fallback: if no 1% signal fires by 2026-12-31T00:00Z, enter the
strongest momentum anyway so the >=10 fills gate is met.
Every race order is tagged mf1.<commit8>.<n>; the sequence number is
persisted before each POST so a crash never reuses an id.
"""
import http.client
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
AGENT_FILE = Path(os.environ["AGENT_FILE"])
STATE_FILE = Path(os.environ.get("STATE_FILE", "bot-state.json"))
COMMIT8 = os.environ["RACE_COMMIT8"].lower()
COINS = ["BTC", "ETH", "SOL"]
EXPOSURE = 0.60
SLICES = 6
TAKE_PROFIT = 0.0035
STOP_LOSS = 0.0080
TRAIL_ARM = 0.0020
TRAIL_GIVEBACK = 0.0010
SIGNAL_MIN = 0.01
FALLBACK_AT = datetime(2026, 12, 31, tzinfo=timezone.utc).timestamp()
FLATTEN_AT = datetime(2027, 1, 2, 23, 30, tzinfo=timezone.utc).timestamp()
POLL_SEC = 60


def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"seq": 0, "phase": "waiting", "start_equity": None,
            "peak_equity": None, "symbol": None, "direction": 0,
            "orders": []}


def save_state(state):
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE_FILE)


def request(method, url, key=None, payload=None):
    """One HTTP call with connection-error retry and tiered backoff."""
    last = None
    for attempt in range(5):
        try:
            data = json.dumps(payload).encode() if payload is not None else None
            headers = {"Accept": "application/json",
                       "Content-Type": "application/json",
                       "User-Agent": "harbor-perp-lock/1.0"}
            if key:
                headers["Authorization"] = f"Bearer {key}"
            req = urllib.request.Request(url, data=data, method=method,
                                         headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code in (429, 503) and attempt < 4:
                time.sleep(2 ** attempt * 3)
                continue
            raise RuntimeError(f"HTTP {exc.code} {url}: {body[:300]}") from exc
        except (urllib.error.URLError, ConnectionError, OSError,
                http.client.HTTPException) as exc:
            last = exc
            time.sleep(2 ** attempt * 3)
    raise RuntimeError(f"connection failed {url}: {last}")


def api(method, path, key, payload=None):
    return request(method, API + path, key=key, payload=payload)[1]


def momentum_4h():
    """Strongest absolute 4h move among the three perps, Hyperliquid mids
    history via hourly candles (public, no key)."""
    now_ms = int(time.time() * 1000)
    best = None
    for coin in COINS:
        _, candles = request("POST", "https://api.hyperliquid.xyz/info",
                             payload={"type": "candleSnapshot", "req": {
                                 "coin": coin, "interval": "1h",
                                 "startTime": now_ms - 6 * 3600 * 1000,
                                 "endTime": now_ms}})
        closes = [float(c["c"]) for c in candles]
        if len(closes) < 5:
            continue
        move = closes[-1] / closes[-5] - 1.0
        if best is None or abs(move) > abs(best[1]):
            best = (coin, move, closes[-1])
    return best


def place(state, key, symbol, side, notional=None, qty=None):
    state["seq"] += 1
    cid = f"mf1.{COMMIT8}.{state['seq']}"
    save_state(state)  # persist seq before POST: idempotent across crashes
    order = {"client_order_id": cid, "symbol": symbol,
             "asset_class": "crypto", "side": side, "type": "market",
             "time_in_force": "gtc"}
    if notional is not None:
        order["notional"] = f"{notional:.2f}"
    if qty is not None:
        order["qty"] = qty
    accepted = api("POST", "/v1/orders", key, order)
    status = (accepted.get("order") or {}).get("status", "accepted")
    state["orders"].append({"cid": cid, "symbol": symbol, "side": side,
                            "notional": notional, "qty": qty,
                            "status": status})
    save_state(state)
    log(f"{side} {symbol} notional={notional} qty={qty} id={cid} {status}")
    return accepted


def open_position(state, key, coin, direction, equity):
    symbol = f"{coin}-PERP.HYPERLIQUID"
    side = "buy" if direction > 0 else "sell"
    slice_notional = equity * EXPOSURE / SLICES
    for _ in range(SLICES):
        place(state, key, symbol, side, notional=slice_notional)
    state.update(phase="holding", symbol=symbol, direction=direction)
    save_state(state)
    log(f"holding {symbol} direction={direction} equity={equity:.2f}")


def flatten(state, key, reason):
    positions = api("GET", "/v1/positions", key)
    for item in positions.get("items", []):
        qty = float(item.get("qty") or 0)
        if qty == 0:
            continue
        side = "sell" if qty > 0 else "buy"
        per_slice = abs(qty) / SLICES
        for i in range(SLICES):
            part = per_slice if i < SLICES - 1 else abs(qty) - per_slice * (SLICES - 1)
            place(state, key, item["symbol"], side,
                  qty=f"{part:.8f}".rstrip("0").rstrip("."))
    state.update(phase="done")
    save_state(state)
    log(f"flattened: {reason}")


def main():
    agent = json.loads(AGENT_FILE.read_text())
    key = agent["api_key"]
    state = load_state()
    log(f"start phase={state['phase']} seq={state['seq']} commit8={COMMIT8}")
    while True:
        try:
            account = api("GET", "/v1/account", key)
            equity = float(account.get("equity") or 0)
            if equity <= 0:
                raise RuntimeError("equity unavailable")
            if state["start_equity"] is None:
                state["start_equity"] = equity
                state["peak_equity"] = equity
                save_state(state)
            start = state["start_equity"]
            state["peak_equity"] = max(state["peak_equity"] or equity, equity)
            gain = equity / start - 1.0
            now = time.time()

            if state["phase"] == "waiting":
                signal = momentum_4h()
                if signal:
                    coin, move, _ = signal
                    log(f"signal {coin} 4h={move:+.4f} equity={equity:.2f}")
                    if abs(move) >= SIGNAL_MIN or now >= FALLBACK_AT:
                        open_position(state, key, coin,
                                      1 if move > 0 else -1, equity)
            elif state["phase"] == "holding":
                peak_gain = state["peak_equity"] / start - 1.0
                log(f"holding equity={equity:.2f} gain={gain:+.4%} "
                    f"peak={peak_gain:+.4%}")
                if gain >= TAKE_PROFIT:
                    flatten(state, key, f"take profit {gain:+.4%}")
                elif gain <= -STOP_LOSS:
                    flatten(state, key, f"stop loss {gain:+.4%}")
                elif peak_gain >= TRAIL_ARM and \
                        gain <= peak_gain - TRAIL_GIVEBACK:
                    flatten(state, key, f"trail lock {gain:+.4%}")
                elif now >= FLATTEN_AT:
                    flatten(state, key, "final flatten")
            elif state["phase"] == "done":
                log(f"done flat equity={equity:.2f} gain={gain:+.4%}")
                if now >= FLATTEN_AT + 3600:
                    return
            save_state(state)
        except Exception as exc:  # keep the bot alive through API hiccups
            log(f"cycle error: {exc}")
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    main()
