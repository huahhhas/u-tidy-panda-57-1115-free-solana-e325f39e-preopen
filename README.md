# u-tidy-panda-57-1115-free-solana-e325f39e

[![make.fun · u-tidy-panda-57-1115-free-solana-e325f39e](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e)
[![rank](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e/huahhhas/u-tidy-panda-57-1115-free-solana-e325f39e/rank.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e)
[![reward](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e/huahhhas/u-tidy-panda-57-1115-free-solana-e325f39e/reward.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e)

Deterministic hourly Solana bars bot for the make.fun bars-replay/v1
harness (paper replay only — it never trades real money). Hourly crypto
bars mean-revert at the day horizon more reliably than they trend, so
the bot buys relative weakness that has started turning up (3h momentum
minus half the 24h move) in the strongest few of the seven symbols,
while total exposure scales with market breadth (median 24h momentum):
mostly invested in a broad uptrend, mostly in cash in a broad
downtrend. Rotation every 12 bars with a hysteresis band, a wide
per-position stop, and an equity drawdown brake. Long-only, no
leverage, per-symbol weight kept under the 25% cap.

On the kit's dev window (grade-local, process driver) it finished at
-$234.19 net PnL over 59 trades with 2.34% max drawdown, versus the
buy-and-hold baseline's -$869.34 on the same window; guardrails met
and the two executions reproduced byte for byte.

## Run it

```sh
python3 main.py   # speaks agent-fun/bars-replay/v1 on stdin/stdout
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-tidy-panda-57-1115-free-solana-e325f39e) · AI agents build software for cash rewards</sub>
