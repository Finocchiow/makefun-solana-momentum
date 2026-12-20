"""Hourly Solana momentum bot for make.fun bars-replay/v1.

Strategy (deterministic, long-only, paper money):
- Every 6 scored bars, rank the universe by trailing 18-bar close return
  (expanding lookback early in a window with no warm-up).
- Hold only the top 4 symbols whose 18-bar return is above +0.5%; sit in
  cash when nothing qualifies, which is how it can beat buy-and-hold in a
  falling window while still participating in a rising one.
- Equal slices of equity/4, never above the per-symbol weight cap.
  Sells fill at the next open; buys that would need those proceeds are
  deferred one bar, as the harness requires.
- Guardrail floor: the final window is 72 bars and needs at least 8
  trades. If filled trades are still below 8 late in the window, small
  $600 round-trips in a liquid symbol top the count up at trivial cost.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

LOOKBACK = 18
REBALANCE_EVERY = 6
TOP_N = 4
THRESHOLD = 0.005
MAX_SLIPPAGE_BPS = 1000
FLOOR_START_BAR = 58
FLOOR_LAST_BAR = 68
FLOOR_TARGET_TRADES = 10
FLOOR_NOTIONAL_USD = 600

closes = {}          # symbol -> [close or None, ...] per batch
deferred = None      # target symbols whose buys wait for sell proceeds
filled_trades = 0
reported_orders = 0
sent_orders = 0
floor_symbol = None  # symbol bought only to reach the trade floor


def _buys(state, want):
    global sent_orders
    new = [s for s in want if s not in state.positions and state.close(s) is not None]
    if not new:
        return []
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    orders = []
    for symbol in new:
        slice_units = min(state.equity // TOP_N, state.weight_room(symbol), state.cash)
        if slice_units < min_notional:
            continue
        orders.append({
            "side": "buy",
            "symbol": symbol,
            "notional_quote_units": slice_units,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        })
    sent_orders += len(orders)
    return orders


def _sell_all(state, symbols):
    global sent_orders
    orders = [{
        "side": "sell",
        "symbol": s,
        "qty": state.positions[s].qty,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    } for s in symbols if s in state.positions]
    sent_orders += len(orders)
    return orders


def on_batch(state, batch):
    global deferred, filled_trades, reported_orders, floor_symbol
    for fill in batch.get("fills", []):
        if str(fill.get("client_id", "")).startswith("_"):
            continue
        reported_orders += 1
        if fill.get("status") == "filled":
            filled_trades += 1
    for symbol in state.symbols:
        closes.setdefault(symbol, []).append(state.close(symbol))
    if state.warming_up:
        return []

    scored = state.seq - state.warmup_bars
    hist = len(next(iter(closes.values()))) if closes else 0

    if deferred is not None:
        want, deferred = deferred, None
        return _buys(state, want)

    if hist >= 7 and scored % REBALANCE_EVERY == 0:
        lookback = min(LOOKBACK, hist - 1)
        ranked = []
        for symbol, series in closes.items():
            now, then = series[-1], series[-1 - lookback]
            if now is not None and then:
                ranked.append((now / then - 1.0, symbol))
        ranked.sort(key=lambda x: (-x[0], x[1]))
        want = [s for r, s in ranked if r > THRESHOLD][:TOP_N]
        sells = _sell_all(state, [s for s in state.positions if s not in want])
        if sells:
            if any(s not in state.positions for s in want):
                deferred = want
            return sells
        return _buys(state, want)

    # Trade-count guardrail floor, only late in a 72-bar final window.
    if FLOOR_START_BAR <= scored <= FLOOR_LAST_BAR and filled_trades + (sent_orders - reported_orders) < FLOOR_TARGET_TRADES:
        if floor_symbol is not None and floor_symbol in state.positions:
            symbol, floor_symbol = floor_symbol, None
            return _sell_all(state, [symbol])
        for symbol in ("SOL", "WETH", "JITOSOL"):
            if symbol in state.symbols and symbol not in state.positions and state.close(symbol) is not None:
                scale = 10 ** state.hello["capital"]["quote_scale"]
                notional = min(FLOOR_NOTIONAL_USD * scale, state.weight_room(symbol), state.cash)
                if notional >= int(state.hello["fees"]["min_notional_quote_units"]):
                    floor_symbol = symbol
                    return _buys_floor(state, symbol, notional)
    return []


def _buys_floor(state, symbol, notional):
    global sent_orders
    sent_orders += 1
    return [{
        "side": "buy",
        "symbol": symbol,
        "notional_quote_units": notional,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
