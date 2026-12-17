"""Free Solana Hourly Bars Sprint bot (paper replay only, no real trading).

Deterministic cross-sectional momentum strategy for the bars-replay/v1
harness: hourly bars, long-only, no leverage, per-symbol weight cap.

Idea, in one paragraph: hourly crypto bars mean-revert at the day
horizon far more reliably than they trend, so the score buys relative
weakness that has started turning up -- short 3h momentum minus half
the 24h move -- in the strongest few names by that blend, while total
exposure scales with market breadth (the median name's 24h momentum):
mostly invested in a broad uptrend, mostly in cash in a broad
downtrend, which is what beating an equal-weight buy-and-hold baseline
over a 72h window requires. Rotation is evaluated every 12 bars with a
hysteresis band so 15 bps round-trip costs are not paid for noise; a
wide per-position stop and an equity drawdown brake cap the left tail;
every order respects the harness caps (weight room, cash on hand,
minimum notional, orders per bar). No clock, no network, no
randomness: the same bars always produce the same orders.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- strategy constants (chosen for hourly crypto bars, not fitted to one window)
TOP_K = 4                 # hold at most this many names
RANK_WEIGHTS = (0.34, 0.27, 0.22, 0.17)  # share of exposure by rank
MAX_WEIGHT = 0.24         # stay under the 25% harness cap (price drift room)
INITIAL_WEIGHT = 0.04     # per-symbol basket weight before any history exists
REBALANCE_BAND = 0.05     # ignore target/current gaps below 5% of equity
EXPOSURE_BASE = 0.45      # exposure at zero breadth
EXPOSURE_SLOPE = 25.0     # exposure change per unit of median momentum
MIN_SCORE = -1.0          # floor score to be held (blend scores are small; rank decides)
TRADE_EVERY = 12           # re-evaluate rotation every 12 bars (stops/exits exempt)
STOP_COOLDOWN = 12        # bars a stopped-out name stays banned
EXIT_BAND = 0.01          # fully exit a zero-target holding above 1% of equity
STOP_LOSS = 0.85          # sell a position worth < 85% of its cost (wide: dips need room)
DD_BRAKE_1 = 0.12         # halve exposure past 12% equity drawdown
DD_BRAKE_2 = 0.18         # go to cash past 18% (guardrail is 25%)
BUY_SLIPPAGE_BPS = 800    # refuse to chase a >8% gap from the last close
SELL_SLIPPAGE_BPS = 10000  # exits always go through

_history = {}             # symbol -> [close, ...] as floats (ratios only)
_peak_equity = 0
_last_seq = -1
_banned_until = {}        # symbol -> seq a stop-loss ban lifts


def _log_return(closes, horizon):
    if len(closes) > horizon and closes[-1] > 0 and closes[-1 - horizon] > 0:
        return math.log(closes[-1] / closes[-1 - horizon])
    return None


def _score(closes):
    """Dip-turning-up score: 3h momentum minus half the 24h move.

    Needs 13 closes so the day-horizon term is meaningful (with a
    warm-up that history is already there; without one the starter
    basket carries the first half day). None without enough history.
    """
    if len(closes) < 13:
        return None
    short = _log_return(closes, 3)
    day = _log_return(closes, 24)
    if short is None:
        return None
    if day is None:
        day = _log_return(closes, 12) or 0.0
    return short - 0.5 * day


def _breadth(all_closes):
    """Median 24h momentum across the universe (market regime)."""
    vals = []
    for closes in all_closes.values():
        for h in (24, 12, 3):
            r = _log_return(closes, h)
            if r is not None:
                vals.append(r)
                break
    if not vals:
        return 0.0
    vals.sort()
    mid = len(vals) // 2
    return vals[mid] if len(vals) % 2 else 0.5 * (vals[mid - 1] + vals[mid])


def target_weights(symbols, all_closes, drawdown):
    """Desired portfolio weights {symbol: fraction of equity}; pure function."""
    priced = [s for s in symbols if all_closes.get(s)]
    if not priced:
        return {}
    scores = {}
    for s in priced:
        sc = _score(all_closes[s])
        if sc is not None:
            scores[s] = sc
    if not scores:
        # No history yet (cold start, no warm-up): a diversified starter
        # basket so the bot is not sitting in cash while signals form.
        return {s: INITIAL_WEIGHT for s in priced}
    breadth = _breadth(all_closes)
    exposure = EXPOSURE_BASE + EXPOSURE_SLOPE * breadth
    exposure = max(0.0, min(0.95, exposure))
    if drawdown > DD_BRAKE_2:
        return {}
    if drawdown > DD_BRAKE_1:
        exposure *= 0.5
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    positive = [(s, sc) for s, sc in ranked if sc > MIN_SCORE][:TOP_K]
    if not positive or exposure <= 0.02:
        # Nothing trending up (or breadth says stay out): cash. The
        # starter basket is sold down by the exit rule, which also
        # supplies the minimum trade count.
        return {}
    weights = {}
    for i, (s, _sc) in enumerate(positive):
        weights[s] = min(MAX_WEIGHT, exposure * RANK_WEIGHTS[i])
    # Redistribute cap overflow to names still under the cap, best first.
    leftover = exposure - sum(weights.values())
    for s, _sc in positive:
        if leftover <= 0:
            break
        add = min(MAX_WEIGHT - weights[s], leftover)
        weights[s] += add
        leftover -= add
    return weights


def on_batch(state, batch):
    global _peak_equity, _last_seq
    for bar in batch.get("bars", []):
        try:
            close = float(bar["c"])
        except (KeyError, TypeError, ValueError):
            continue
        if close > 0:
            _history.setdefault(bar["symbol"], []).append(close)
    if state.warming_up or state.seq == _last_seq:
        return []
    _last_seq = state.seq
    equity = state.equity
    if equity <= 0:
        return []
    _peak_equity = max(_peak_equity, equity)
    drawdown = 1.0 - equity / _peak_equity if _peak_equity else 0.0

    symbols = [s["symbol"] for s in state.hello["symbols"]]
    targets = target_weights(symbols, _history, drawdown)
    for symbol in list(targets):
        if state.seq < _banned_until.get(symbol, -1):
            del targets[symbol]
    allow_rotation = state.seq % TRADE_EVERY == 0
    caps = state.hello["caps"]
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    max_orders = int(caps["max_orders_per_bar"])

    orders = []
    # Sells first: exits, stops, and trims. (Proceeds cannot fund buys in
    # the same reply, so buys below are sized from cash already on hand;
    # the target is re-evaluated next bar and topped up then.)
    for symbol in symbols:
        held = state.positions.get(symbol)
        if not held or held.qty <= 0:
            continue
        value = state.value(symbol, held.qty)
        if value <= 0:
            continue
        target_value = targets.get(symbol, 0.0) * equity
        stopped = held.cost > 0 and value < STOP_LOSS * held.cost
        excess = value - target_value
        if stopped:
            _banned_until[symbol] = state.seq + STOP_COOLDOWN
            sell_qty = held.qty
        elif target_value == 0 and value > EXIT_BAND * equity:
            sell_qty = held.qty
        elif allow_rotation and excess > REBALANCE_BAND * equity:
            sell_qty = int(held.qty * excess / value)
        else:
            continue
        if sell_qty <= 0:
            continue
        sell_qty = min(sell_qty, held.qty)
        if state.value(symbol, sell_qty) < min_notional and sell_qty != held.qty:
            continue
        orders.append({"side": "sell", "symbol": symbol, "qty": sell_qty,
                       "max_slippage_bps": SELL_SLIPPAGE_BPS})
        if len(orders) >= max_orders:
            return orders
    # Buys: fill underweight targets from cash on hand, best target first.
    if not allow_rotation:
        return orders[:max_orders]
    cash = state.cash
    buys = []
    for symbol, weight in sorted(targets.items(), key=lambda kv: (-kv[1], kv[0])):
        held = state.positions.get(symbol)
        value = state.value(symbol, held.qty) if held else 0
        deficit = int(weight * equity - value)
        if deficit <= REBALANCE_BAND * equity and value > 0:
            continue
        if deficit < min_notional:
            continue
        amount = min(deficit, cash, state.weight_room(symbol))
        if amount < min_notional:
            continue
        buys.append({"side": "buy", "symbol": symbol,
                     "notional_quote_units": amount,
                     "max_slippage_bps": BUY_SLIPPAGE_BPS})
        cash -= amount
    orders.extend(buys)
    return orders[:max_orders]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
