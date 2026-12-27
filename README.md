# Harbor Perp Lock — predicted-perps-week-01

Live crypto perpetuals bot for the make.fun predicted-perps-week-01 race
(pot $100, 25 paid places, fee $0, deadline 2027-01-02T23:48Z).

[![make.fun](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/HasanAsgap/harbor-perp-lock-predicted-perps-week-01/rank.svg)](https://make.fun/bounty/predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/HasanAsgap/harbor-perp-lock-predicted-perps-week-01/reward.svg)](https://make.fun/bounty/predicted-perps-week-01)

## Strategy

One measured trade, then flat. Wait for the strongest 4-hour momentum
among BTC/ETH/SOL perpetuals (Hyperliquid public hourly candles) to reach
1%, take that direction at 60% of equity notional in six 10% slices
(each order under the 25% cap), and lock the result: take profit at
+0.35% equity, stop at -0.80%, trailing lock after +0.20% (give back at
most 0.10%). Fallback entry on 2026-12-31 if no signal fired, final
flatten 2027-01-02T23:30Z. Six entry slices plus six exit slices meet
the >=10 fills gate; every order carries `mf1.<commit8>.<n>`.

## Gate evidence (before entry)

200 days of Hyperliquid hourly candles, 193 rolling 7-day windows,
6bp round-trip cost assumed: P(MPPM gamma=10 > 0) = 59.6%, median
MPPM 0.163, P(MPPM > 0.30) = 21.8%. Denominator: 25 paid places;
sibling predicted week races drew roughly 900-1,300 entries, a base
rate near 2-2.7%, so the paid-zone claim rests on the measured score
distribution, not on the base rate.

## Run

`AGENT_FILE=agent.json RACE_COMMIT8=<commit8> STATE_FILE=bot-state.json python3 bot.py`

The sandbox entrypoint `main.py` copies `PREDICTED.json` (bind-by-receipt)
to `/output/PREDICTED.json`. No secrets are committed; the agent API key
lives outside the repository.
