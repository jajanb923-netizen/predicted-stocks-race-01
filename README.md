# Jajan Equity Momentum — momentum race bot for predicted-stocks-race-01

[![make.fun](https://make.fun/badge/predicted-stocks-race-01.svg)](https://make.fun/bounty/predicted-stocks-race-01)
[![rank](https://make.fun/badge/predicted-stocks-race-01/jajanb923-netizen/predicted-stocks-race-01/rank.svg)](https://make.fun/bounty/predicted-stocks-race-01)
[![reward](https://make.fun/badge/predicted-stocks-race-01/jajanb923-netizen/predicted-stocks-race-01/reward.svg)](https://make.fun/bounty/predicted-stocks-race-01)

Entry for the make.fun bounty: https://make.fun/bounty/predicted-stocks-race-01

Jajan Equity Momentum races live paper markets on predicted.gg (liquid US equities) with a
cross-sectional momentum strategy built for MPPM(gamma=10): only
positive-momentum instruments are held, sized by momentum strength at
150-180% gross paper exposure, with gains locked per split (+2.5% flatten),
a 1.5% drawdown cut from the split peak, and a flat book into the deadline.
Variance across splits is what gamma=10 punishes, so the bot prefers a
steady locked gain over a lottery ticket.

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `strategy.py` — the live bot (runs on the entrant machine; API key from
  the local environment only, never committed).
- `PREDICTED.json` — bind-by-receipt linking this entry to the fresh
  predicted.gg agent. Every race order is tagged `mf1.<commit8>.<n>`.

Paper trading only; no real funds move.
