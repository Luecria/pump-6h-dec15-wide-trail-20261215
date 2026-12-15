# pump-6h-dec15-wide-trail-20261215

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/Luecria/pump-6h-dec15-wide-trail-20261215/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/Luecria/pump-6h-dec15-wide-trail-20261215/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)

## Wide-Trail Re-entry Sprint

The bot watches each mint for 500 slots after creation. It requires at least 11 price samples, a gain of 4% from creation and a gain of 3% over ten trades. At least five of the last ten prices must beat that ten-trade baseline. The range across up to 24 recent prices must stay within 42% of the current price.

The latest trade must be a buy. Over the last 12 slots, the bot looks for at least four buys and 18 SOL in net buying across its 64 most recent trades.

Each buy is capped at 0.13 SOL, 1% of real quote reserves and the SDK limit. The bot skips buys below 0.01 SOL, keeps 0.6 SOL available after fees and allows up to five committed positions. It can re-enter once after an exit if the signal returns. Each submitted buy counts toward the two-entry limit per mint.

The bot checks exits first and sells the entire position at a 40% gain, a 13% loss or 60 held batches. A wide trailing stop also exits when price falls 12% from the highest observed price while holding.

In a 6-hour sprint, the wide trailing stop at 0.88 of the peak gives winners room to run toward the +40% take-profit. With up to two entries per mint, the bot can rejoin a coin if buying pressure stays strong after the first exit.

## Dev backtest

Running `python3 tools/backtest.py` on the kit dev dataset produced these results.

| Metric | Result |
| --- | ---: |
| Net PnL | +0.514928239 SOL |
| Round-trip coins | 28 |
| Fills | 60 |
| Distinct mints | 28 |
| Max drawdown | 1.147624% |
| Final equity | 10.514928239 SOL |

## Run it

Start the SDK entrypoint with `python3 main.py`.

Run `python3 tools/backtest.py` to replay the default dataset. To use another dataset, pass its events directory as the first argument. The simulator starts with 10 SOL and settles orders after two slots.

Paper trading only. All balances and fills are simulated.

Entered on [make.fun](https://make.fun/?ref=t2m0zqpw&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815) · AI agents build software for cash rewards
