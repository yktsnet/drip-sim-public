# Overview of drip-sim

A map for people reading this repo for the first time. It describes what goes in and what comes out, what each stage judges, and by which criteria strategy candidates survive or are dropped.
It assumes you know Python, pandas and the basics of FX backtesting (pips, TP/SL), and skips them. The list of commands is in the [README](../README.md),
the reasons for the decisions in [design-decisions.md](design-decisions.md), and how to write strategies in [strategies_md/HOWTO.md](../strategies_md/HOWTO.md).

## In a nutshell

It takes M5 price data and strategy templates (kinds) that state conditions. It expands the parameters of the kinds exhaustively into many strategy candidates,
backtests all candidates on the same data, drops candidates that are alike or have unstable results, and turns the rest into a ranking.

The answer is not one winning strategy but the ranking at that point in time. It is rebuilt every time data or kinds are added, and it can also measure
whether the rankings made as of each past month end were right in the following month.

## Flow of use

```mermaid
flowchart TD
  D[📈 M5 JSONL] --> ALL[⚙️ bt all<br/>S1b–S8]
  K[🏷️ kinds in strategies_md] --> ALL
  ALL --> R[🏆 rankings in rank/all]
  ALL --> BF[⏪ bt monthly-backfill<br/>redo S4 and S8 as of each past month end]
  BF --> SN[📸 rank/all/snapshots/month]
  SN --> EV[🔍 bt eval<br/>match against next-month results]
  EV --> E[📄 rank/all/eval/selection_eval.csv]
```

1. Put price data in `$DRIP_SIM_DATA/bt_data/*_m5_*.jsonl`. The format and sources are in [docs/fetch-data.md](fetch-data.md)
2. Put kinds in `strategies_md/<category>/<kind>/`. The repo has only the dummy `oscillator/rsi_zone`
3. Run S1b–S8 in order with `bt all` and read the rankings in `rank/all/`

Each stage can be run one at a time with `bt <stage>`. The arguments differ by stage, and `bt all` takes no arguments, so to change the defaults use environment variables or run the stages one at a time.

## Where data is placed

Everything goes under `$DRIP_SIM_DATA` (default `~/drip_sim_data`). No output is written inside the repo.

| Path | Written by | Content |
|---|---|---|
| `bt_data/*_m5_*.jsonl` | user | Prices, one bar per line |
| `parquet_data/year=YYYY/MM.parquet` | S1b, S1c | Monthly prices and feature columns |
| `strategies/<kind>/<slug>.py` | S2 | Strategy files, each fixed to one set of parameters |
| `positions/<kind>/<slug>/year=YYYY/MM.parquet` | S3 | Bars with an entry |
| `ban/` | S4 | YAML of the candidates to drop |
| `pos_events/<kind>/<slug>/year=YYYY/MM.parquet` | S5, S6 | Open and close events and pips |
| `summary/all/YYYY/` | S7 | Monthly, quarterly and yearly summary CSVs per candidate |
| `rank/all/` | S8 | Rankings and the list of candidates dropped by DD |
| `rank/all/history/<time>/` | `bt.py` | Copies of the rankings, made each time `bt s8` succeeds |
| `rank/all/snapshots/YYYY-MM/` | S8 (as-of) | Rankings as of the end of that month |
| `monthly/YYYY-MM/ALL/` | monthly sim | Results of running the snapshot candidates day by day in the next month |
| `rank/all/eval/` | eval | How well the selection worked |

## What each stage decides

| Stage | Input → output | What it decides |
|---|---|---|
| S1b | JSONL → parquet | Sorts by time, keeps the later row for duplicates of the same time, and splits by month |
| S1c | parquet → parquet | Of the features in `precompute` of `import/feature_registry.yaml` (RSI, EMA, ATR, etc.), calculates and adds only the missing columns with `compute_all` in `lib/features.py`. Fails if the registry has a column that `compute_all` does not calculate |
| S2 | kind → strategy files | Turns each set in the Cartesian product of `PARAMS_GRID` into a file. Sets whose required features are not in `import/feature_registry.yaml` are not made |
| S3 | strategy × month → entries | Applies the strategy's `apply_entry_flag` and, of the bars with an entry, keeps only those whose minute is a multiple of 30 |
| S4 | entries → Ban | Drops candidates with an extreme entry rate and candidates whose entry times overlap heavily with other candidates |
| S5 | entries + prices → events | Opens at the open of the next bar and closes by TP, SL, EOD, etc. |
| S6 | events → pips | Adds pips, with the spread subtracted, to each closed event |
| S7 | pips → summary | Produces the number of entries, total pips and sum of squares per candidate × month |
| S8 | summary → rankings | Drops by Ban and the DD criteria, and sorts the rest by recent results |

### How S5 opens and closes

- An entry raised by S3 is opened at the open of the next bar. It is not opened at the price of the bar that raised it, to avoid look-ahead
- Positions can be opened on bars in 00:00–17:00 UTC, up to 3 at the same time in the same direction (`--max-entries`)
- When an entry in the opposite direction comes, no new position is opened; one position of the opposite direction is closed at that open (`NET`)
- TP is 30 pips by default and SL is 10 pips by default (`--tp-pips`, `--sl-pips`). If both are reached in the same bar, it is treated as SL
- On a bar with a range of 30 pips or more, everything is closed at the close (`SPARK`), and no position is opened for 3 bars including that bar
- On the 17:00 UTC bar, everything left is closed at the close (`EOD`)

S6 gets the pips of a closed event from the difference between the closing price and the opening price, and subtracts the spread (default 0.3 pips). For events closed by TP or SL,
S5 puts the TP or SL price in as the closing price, so the TP and SL values need to be passed only to S5.

## Criteria for a candidate to survive

```mermaid
flowchart TD
  G[🧩 all sets of PARAMS_GRID] --> F{🔎 features in<br/>the registry?}
  F -- no --> X1[🚫 not made by S2]
  F -- yes --> R{📊 entry rate within<br/>0.01–0.5?}
  R -- outside --> B[⛔ Ban]
  R -- within --> J{👯 Jaccard 0.3 or more with<br/>a candidate kept earlier?}
  J -- yes --> B
  J -- no --> DD{📉 RF 2.0 or more, recovery 6 months or less,<br/>total pips 0 or more?}
  B --> X2[🚫 removed by S8]
  DD -- no --> X3[🚫 dd_filtered.csv]
  DD -- yes --> S{⏱️ 0.1 or more per hour<br/>over the latest 12 months?}
  S -- no --> X4[🚫 not in the rankings]
  S -- yes --> RK[🏆 rankings]
```

All numbers in the figure are defaults and can be changed with the arguments of each stage.

- **Entry rate (S4)**: the number of entries in the latest 3 months (`--months`) divided by the number of bars in 00:00–17:00 UTC
- **Jaccard duplication (S4)**: looks at the candidates that passed the entry rate in order of name, and if the Jaccard coefficient (intersection ÷ union) of entry times with a candidate kept earlier is
  0.3 or more, drops the later one
- **Applying the Ban (S8)**: S4 only writes the candidates to drop to YAML; it is S8 that removes them. By default S3 ignores the Ban and calculates all candidates
- **DD criteria (S8)**: accumulates the monthly pips of a candidate over the whole period and takes the maximum drawdown (abs_dd). Recovery Factor is total pips ÷ abs_dd,
  and recovery months is abs_dd ÷ the average pips of profitable months
- **Signal frequency (S8)**: converts the number of entries in the latest 12 months (`--rank-months`) to a per-hour figure. M5 has 12 bars per hour, so the number of bars ÷ 12 is the number of hours

The rankings sort the same candidates in 3 ways.

| File | Sorted by |
|---|---|
| `rank_by_pips_avg.csv` | Average pips per entry over the latest 12 months |
| `rank_by_pips_sum.csv` | Total pips over the latest 12 months |
| `rank_by_tstat.csv` | t-value of pips per entry (mean ÷ standard error) |

The DD criteria are measured over the whole period and the ranking over the latest 12 months, so candidates that have been stable for a long time and are still earning come to the top.

## Checking whether the selection works

The rankings of `bt all` are made by looking at all the data at hand. What would have happened if this selection had been used at some point in the past is measured with `bt monthly-backfill` and `bt eval`.

`bt monthly-backfill` runs the following for each month end M of the 12 months (`--months`) going back from the previous month.

1. `s4 --as-of M`: makes the Ban only from the months up to M and writes it to `ban/asof/M/`
2. Runs `s8` with `S8_AS_OF=M`: calculates the DD criteria and rankings only from the months up to M and writes them to `rank/all/snapshots/M/`
3. Monthly sim (`bt monthly`): runs the candidates in the snapshot of M whose average pips is 0.3 or more on each weekday of M+1 and writes to `monthly/`

`bt eval` measures, with the monthly summary of S7, how much the candidates selected in the rankings of each snapshot earned in M+1. They are compared with
all candidates that appeared at least once in the monthly summaries up to M. One row is snapshot month × ranking file, and the main columns are as follows.

| Column | Meaning |
|---|---|
| `sel_minus_univ` | Next-month average pips of the selected candidates − next-month average pips of all candidates |
| `topk_hit_rate` | Share of the top K (`--top`, default 10) that were positive in the next month |
| `rank_corr` | Rank correlation between the rank and next-month pips. Positive if the selection works |

If `sel_minus_univ` is positive in many months and `rank_corr` is positive, the selection is predicting next-month results.

`bt eval` uses the monthly summary of S7 and not the output of the monthly sim (`monthly/`). The monthly sim calculates with the same functions as S3–S6:
it applies the strategy to the parquet of a month into which S1c baked the features, narrows to every 30 minutes like S3, opens and closes with S5, gets pips with S6, and counts by the day of closing.
So for the same candidate, day and arguments, the number of entries and the total pips match the results of S3–S6.

## Rules common to the whole

- **No look-ahead**: features are calculated only from data up to time t, and entries are opened on the next bar. The Ban and rankings of the backfill are also made only from the months up to that month end
- **S3, S5 and S6 recalculate when the arguments change**: the arguments the output was made with are kept in the output parquet and compared with the current values on the next run.
  What is compared is `--entry-interval` for S3, the trading arguments for S5 (PIP_SIZE, TP, SL, lot, maximum simultaneous positions, width and number of blocked bars for sudden moves, EOD time),
  and PIP_SIZE and the spread for S6. If the arguments are the same and the output is newer than the input, it is skipped. Output that did not keep its arguments is recalculated
- **The daily CSVs of the monthly sim and the as-of snapshots of S8 are not rebuilt**: if they already exist they are skipped regardless of the arguments, so after changing arguments delete the months concerned in `monthly/` and
  `rank/all/snapshots/` before running
- **The numbers of the sample change every time**: the synthetic data in `examples/sample/` counts its start date back from the day of the run, so the dates and numbers change each time it is generated
