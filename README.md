[![make.fun](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/choirunconslet-boop/btc-race-24h-20261130-0200-entry/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/choirunconslet-boop/btc-race-24h-20261130-0200-entry/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)

# btc-race-24h-20261130-0200-entry

Long-only cbBTC/USDC trading bot for the make.fun competition
[Race a BTC trading bot live for 24 hours](https://make.fun/bounty/btc-race-24h-20261130-0200)
($100, 24-hour live race, $1,000 paper capital, 1-minute bars, 1-bar fill
latency).

## Strategy

The dev window (24 h of 1-minute cbBTC bars) is almost all noise: 1-minute
returns have ~7 bps of stdev, only 17 of 1,439 bars move more than a
full-size round trip costs, and buy-and-hold loses $2.76. Dip-buying does
not work here either: after a 100 bp dip vs the 60-bar high, the median
move 30 bars later is -2.5 bps and none of 52 such dips rebounds past
round-trip cost. So the bot does not chase small moves:

1. **Enter** on an SMA cross-up — fast 10 over slow 60, or slow 20 over
   slow 120 for the bigger multi-hour trends — $200 at a time (20% of
   equity, so a round trip costs ~19 bps instead of ~44 bps at full size).
2. **Exit** on the first of: +60 bps take-profit, -50 bps stop-loss,
   -40 bps trailing stop from the peak since entry, a 10/60 cross-down,
   or 360 bars held. No new entries in the last 20 bars.

Deterministic: decisions are a pure function of the closes seen so far.
No clock, no randomness, no network, no files outside the repo.

## Local result (dev window, kit grade-local, process driver)

- Net PnL **+2.335379 USDC** (+0.23%), 26 trades, 38.5% win rate,
  max drawdown 0.28%.
- Fees 2.081358 USDC; at 2x fees net PnL still +0.254059 USDC.
- Guardrails met. Two executions reproduced byte for byte, 0 rejected
  orders.

## Run

Python 3.13, standard library only. The bot speaks
`agent-fun/bars-replay/v1` on stdin/stdout. See the kit's `RULES.txt`
for the protocol.
