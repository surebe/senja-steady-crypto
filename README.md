# Senja Steady Crypto

[![make.fun](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/surebe/senja-steady-crypto/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/surebe/senja-steady-crypto/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01)

Entry for the make.fun bounty
[predicted-crypto-race-01](https://make.fun/bounty/predicted-crypto-race-01):
a live crypto paper-trading bot on predicted.gg over a 24-hour race window,
scored by annualized MPPM(gamma=10) over two 12-hour UTC splits.

## Strategy in one line

Win both splits steadily instead of lotterying one: small diversified
long-only spot positions in liquid crypto majors, inverse-volatility
weights, a momentum/trend filter, regime-scaled gross exposure
(12–55% of equity), a hard per-split drawdown stop, gain lock-in caps,
and a flatten into the deadline. Gamma=10 punishes split-to-split
variance, so every rule trades raw upside for a steadier pair of splits.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `$MAKEFUN_OUTPUT_DIR/PREDICTED.json` (offline, no secrets).
- `PREDICTED.json` — bind-by-receipt file linking this entry to the fresh
  predicted.gg agent `senja-steady-crypto-2bmx`.
- `bot.py` — the live trading bot (runs on the entrant's machine against
  `https://api.predicted.gg`; prices from Binance Vision public klines).
  Every race order is tagged `mf1.<commit8>.<n>`.
- `STRATEGY.md` — full strategy and risk rules.

## Running the bot

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit, first 8 hex> python3 bot.py
```

Never commit the API key. MIT licensed.
