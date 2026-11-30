"""cbBTC/USDC swing bot for make.fun btc-race-24h-20261130-0200.

Long-only trend follower on 1-minute cbBTC closes (Orca Whirlpool, Solana).
Speaks agent-fun/bars-replay/v1 on stdin/stdout, standard library only.

Strategy (chosen from the dev window's own numbers, 28-29 Nov 2026):
- The dev window is noise-dominated: 1-minute returns have ~7 bps of
  stdev, only 17 of 1439 bars move more than a full-size round trip costs,
  and buy-and-hold loses $2.76. Dip-buying does not work here either: after
  a 100 bp dip vs the 60-bar high, the median move 30 bars later is
  -2.5 bps and none of 52 such dips rebounds past round-trip cost.
- What does work is riding the window's few multi-hour trends. The bot
  enters on an SMA cross-up (fast 10 over slow 60, or slow 20 over slow
  120 for the bigger moves), $200 at a time (20% of the $1,000 start, so a
  round trip costs ~19 bps instead of ~44 bps at full size), and exits on
  the first of: +60 bps take-profit, -50 bps stop-loss, -40 bps trailing
  stop from the peak since entry, a 10/60 cross-down, or 360 bars held.
- Offline replay of the dev window with the kit's fill model (next-bar
  open, 4 bps fee, 2 bps slippage, constant-product impact vs open depth):
  net PnL +$2.34, 26 trades, max drawdown 0.28%.

Deterministic: decisions are a pure function of the closes seen so far.
No clock, no randomness, no network, no files outside the repository.
"""

import json
import sys

SYMBOL = "CBBTC"
# Order sizing: $200 per buy in quote units (USDC, 6 decimals).
BUY_USDC = 200_000_000
MIN_BUY_USDC = 100_000_000
# Exits, in basis points against the position's cost (take-profit /
# stop-loss) or against the peak close since entry (trailing stop).
TAKE_PROFIT_BPS = 60
STOP_LOSS_BPS = -50
TRAIL_STOP_BPS = -40
MAX_HOLD_BARS = 360
# Stop opening new positions this many bars into the window so the last
# position is closed by the exit rules instead of the final flatten.
TAIL_BARS = 20
# Slippage allowance vs the latest close, in bps. Fills move ~2 bps of
# modelled slippage plus a few bps of impact on a $200 order; 200 bps
# only guards against a wild 1-minute gap and is never binding in
# practice on this window.
MAX_SLIPPAGE_BPS = 200


def _mean(values):
    return sum(values) / len(values)


class Bot:
    def __init__(self, hello):
        self.hello = hello
        self.capital = hello["capital"]
        self.quote_scale = int(self.capital["quote_scale"])
        self.caps = hello["caps"]
        self.symbols = {s["symbol"]: s for s in hello["symbols"]}
        self.warmup_bars = int(hello.get("warmup_bars") or 0)
        self.closes = []          # CBBTC closes, ints at price_scale 5
        self.cash = int(self.capital["quote_units"])
        self.qty = 0              # held CBBTC, ints at qty_scale 8
        self.cost = 0             # position cost, quote units
        self.entry_bar = -1       # index into closes[] of the buy bar
        self.peak_since_entry = 0
        self.next_client = 1
        self.bars_seen = 0

    def _client_id(self):
        cid = "o%d" % self.next_client
        self.next_client += 1
        return cid

    def _sma(self, window, back=0):
        """Mean of the last `window` closes, `back` bars ago (0 = latest)."""
        end = len(self.closes) - back
        return _mean(self.closes[end - window:end])

    def _position_value(self):
        """Current position value in quote units at the latest close."""
        if self.qty == 0 or not self.closes:
            return 0
        sym = self.symbols[SYMBOL]
        price = self.closes[-1]
        return (self.qty * price * (10 ** self.quote_scale)
                // (10 ** (int(sym["qty_scale"]) + int(sym["price_scale"]))))

    def _decide(self, seq):
        """Orders for this batch, as wire dicts."""
        if seq < self.warmup_bars:
            return []
        if len(self.closes) < 121:
            return []
        f10 = self._sma(10)
        s60 = self._sma(60)
        f20 = self._sma(20)
        s120 = self._sma(120)
        f10_prev = self._sma(10, back=1)
        s60_prev = self._sma(60, back=1)
        f20_prev = self._sma(20, back=1)
        s120_prev = self._sma(120, back=1)

        if self.qty == 0:
            if self.bars_seen >= 1420:
                return []
            cross_fast = f10_prev <= s60_prev and f10 > s60
            cross_slow = f20_prev <= s120_prev and f20 > s120
            if not (cross_fast or cross_slow):
                return []
            size = min(BUY_USDC, self.cash)
            if size < MIN_BUY_USDC:
                return []
            self.entry_bar = len(self.closes) - 1
            self.peak_since_entry = self.closes[-1]
            return [{"side": "buy",
                     "client_id": self._client_id(),
                     "symbol": SYMBOL,
                     "notional_quote_units": str(size),
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]

        # Holding: exit on the first rule that fires.
        self.peak_since_entry = max(self.peak_since_entry, self.closes[-1])
        value = self._position_value()
        pnl_bps = (value - self.cost) * 10000 // self.cost if self.cost else 0
        trail_bps = ((self.closes[-1] - self.peak_since_entry) * 10000
                     // self.peak_since_entry)
        held = (len(self.closes) - 1) - self.entry_bar
        if (pnl_bps >= TAKE_PROFIT_BPS
                or pnl_bps <= STOP_LOSS_BPS
                or trail_bps <= TRAIL_STOP_BPS
                or f10 < s60
                or held >= MAX_HOLD_BARS
                or self.bars_seen >= 1420):
            return [{"side": "sell",
                     "client_id": self._client_id(),
                     "symbol": SYMBOL,
                     "qty": str(self.qty),
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []

    def _apply_account(self, account):
        self.cash = int(account["cash_quote_units"])
        self.qty = 0
        self.cost = 0
        for pos in account.get("positions", []):
            if pos["symbol"] == SYMBOL:
                self.qty = int(pos["qty"])
                self.cost = int(pos["cost_quote_units"])

    def apply_message(self, msg, outstream):
        """Handle one harness message; returns False after done."""
        kind = msg.get("type")
        if kind == "batch":
            self.bars_seen += 1
            for bar in msg.get("bars", []):
                if bar.get("symbol") == SYMBOL:
                    self.closes.append(int(bar["c"]))
            self._apply_account(msg["account"])
            orders = self._decide(msg["seq"])
            reply = json.dumps({"type": "reply", "seq": msg["seq"],
                                "orders": orders},
                               separators=(",", ":"), ensure_ascii=False)
            outstream.write(reply + "\n")
            outstream.flush()
            return True
        if kind == "done":
            self._apply_account(msg["account"])
            return False
        raise ValueError("unknown message type: %r" % kind)


def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        if msg.get("type") == "hello":
            if msg.get("protocol") != "agent-fun/bars-replay/v1":
                raise ValueError("unexpected protocol: %r" % msg.get("protocol"))
            bot = Bot(msg)
            continue
        if bot is None:
            raise ValueError("message before hello: %r" % msg.get("type"))
        if not bot.apply_message(msg, sys.stdout):
            return
    raise ValueError("input ended before done")


if __name__ == "__main__":
    main()
