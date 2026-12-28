# Overview of drip-sim

A map for people reading this repo for the first time. It describes what goes in and what comes out, what each stage judges, and by which criteria strategy candidates survive or are dropped.
It skips Python, pandas, and the basics of FX backtesting (pips, TP/SL). See the [README](../README.md) for the list of commands,
[design-decisions.md](design-decisions.md) for the reasons behind the decisions, and [strategies_md/HOWTO.md](../strategies_md/HOWTO.md) for how to write strategies.

## In a nutshell

drip-sim takes M5 price data and strategy templates (kinds) that describe conditions. It expands every parameter combination of each kind into a strategy candidate,
backtests all candidates on the same data, drops those that resemble each other or have unstable results, and ranks the rest.

The output is not a single winning strategy but the ranking as of that moment. You rebuild it every time you add data or kinds, and you can also measure
whether the rankings as of each past month end held up in the following month.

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

You can run stages one at a time with `bt <stage>`. Each stage takes different arguments and `bt all` takes none, so to change the defaults, use environment variables or run the stages individually.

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
| `rank/all/history/<time>/` | `bt.py` | Copies of the rankings, saved each time `bt s8` succeeds |
| `rank/all/snapshots/YYYY-MM/` | S8 (as-of) | Rankings as of the end of that month |
| `monthly/YYYY-MM/ALL/` | monthly sim | Results of running the snapshot candidates day by day in the next month |
| `rank/all/eval/` | eval | How well the selection worked |

## What each stage decides

| Stage | Input → output | What it decides |
|---|---|---|
| S1b | JSONL → parquet | Sorts by time, keeps the later row for duplicates of the same time, and splits by month |
| S1c | parquet → parquet | Takes the features listed under `precompute` in `import/feature_registry.yaml` (RSI, EMA, ATR, etc.), and calculates and adds only the missing columns with `compute_all` in `lib/features.py`. Fails if the registry has a column that `compute_all` does not calculate |
| S2 | kind → strategy files | Writes one file per combination in the Cartesian product of `PARAMS_GRID`. Skips combinations whose required features are not in `import/feature_registry.yaml` |
| S3 | strategy × month → entries | Applies the strategy's `apply_entry_flag` and keeps only the entry bars whose minute is a multiple of 30 |
| S4 | entries → Ban | Drops candidates with an extreme entry rate and candidates whose entry times overlap heavily with other candidates |
| S5 | entries + prices → events | Opens at the open of the next bar and closes on TP, SL, EOD, a sudden move, or an opposite entry |
| S6 | events → pips | Adds pips, with the spread subtracted, to each closed event |
| S7 | pips → summary | Produces the number of entries, total pips and sum of squares per candidate × month |
| S8 | summary → rankings | Drops by Ban and the DD criteria, and sorts the rest by recent results |

### How S5 opens and closes

- An entry from S3 opens at the next bar's open, not at a price of the signal bar, to avoid look-ahead
- Positions can be opened on bars in 00:00–17:00 UTC, with at most 3 open in the same direction (`--max-entries`)
- An entry against an open position opens nothing new; it closes one of those positions at that open (`NET`)
- TP defaults to 30 pips and SL to 10 pips (`--tp-pips`, `--sl-pips`). Both are checked from the entry bar on. If one bar reaches both, it counts as SL
- A bar with a range of 30 pips or more closes everything at its close (`SPARK`), and nothing opens for 3 bars, that bar included
- The 17:00 UTC bar closes everything left at its close (`EOD`)

S6 calculates each closed event's pips from the difference between the closing and opening prices, then subtracts the spread (default 0.3 pips). For events closed by TP or SL,
S5 records the TP or SL price as the closing price, so you only need to pass the TP and SL values to S5.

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

The numbers in the figure are defaults and can be changed with the arguments of each stage, except the condition that total pips be 0 or more, which is fixed.

- **Entry rate (S4)**: the number of entries in the latest 3 months (`--months`) divided by the number of bars in 00:00–17:00 UTC
- **Jaccard duplication (S4)**: goes through the candidates that passed the entry rate in name order. If the Jaccard coefficient (intersection ÷ union) of a candidate's entry times with those of a candidate already kept is
  0.3 or more, drops the later one
- **Applying the Ban (S8)**: S4 only writes the candidates to drop to YAML; S8 removes them. By default S3 ignores the Ban and calculates all candidates
- **DD criteria (S8)**: accumulates a candidate's monthly pips over the whole period and takes the maximum drawdown (abs_dd). Recovery Factor is total pips ÷ abs_dd,
  and recovery months is abs_dd ÷ the average pips of profitable months
- **Signal frequency (S8)**: converts the number of entries in the latest 12 months (`--rank-months`) to a per-hour figure. M5 has 12 bars per hour, so the number of bars ÷ 12 is the number of hours

The rankings sort the same candidates in 3 ways.

| File | Sorted by |
|---|---|
| `rank_by_pips_avg.csv` | Average pips per entry over the latest 12 months |
| `rank_by_pips_sum.csv` | Total pips over the latest 12 months |
| `rank_by_tstat.csv` | t-value of pips per entry (mean ÷ standard error) |

The DD criteria are measured over the whole period and the ranking over the latest 12 months, so the top goes to candidates that have been stable for a long time and are still earning.

## Checking whether the selection works

`bt all` builds its rankings from all the data you have. To measure what would have happened if you had used this selection at some point in the past, use `bt monthly-backfill` and `bt eval`.

`bt monthly-backfill` runs these steps for each month end M of the 12 months (`--months`) up to the previous month.

1. `s4 --as-of M`: builds the Ban from the months up to M only and writes it to `ban/asof/M/`
2. Runs `s8` with `S8_AS_OF=M`: calculates the DD criteria and rankings from the months up to M only and writes them to `rank/all/snapshots/M/`
3. Monthly sim (`bt monthly`): runs the candidates in M's snapshot whose average pips is 0.3 or more on each weekday of M+1 and writes to `monthly/`

`bt eval` uses S7's monthly summary to measure how much the candidates selected in each snapshot's rankings earned in M+1, compared with
all candidates that appeared at least once in the monthly summaries up to M. Each row is one snapshot month × ranking file. The main columns are:

| Column | Meaning |
|---|---|
| `sel_minus_univ` | Next-month average pips of the selected candidates − next-month average pips of all candidates |
| `topk_hit_rate` | Share of the top K (`--top`, default 10) that were positive in the next month |
| `rank_corr` | Rank correlation between the rank and next-month pips. Positive if the selection works |

If `sel_minus_univ` is positive in many months and `rank_corr` is positive, the selection is predicting next-month results.

`bt eval` reads S7's monthly summary, not the output of the monthly sim (`monthly/`). The monthly sim uses the same functions as S3–S6:
it applies the strategy to a month of parquet with S1c's features baked in, thins entries to every 30 minutes like S3, opens and closes with S5, calculates pips with S6, and counts by closing day.
So for the same candidate, day, and arguments, the number of entries and the total pips match the results of S3–S6.

## Common rules

- **No look-ahead**: features are calculated only from data up to time t, and entries are opened on the next bar. The Ban and rankings of the backfill are also made only from the months up to that month end
- **S3, S5 and S6 recalculate when the arguments change**: each output parquet records the arguments it was made with, and the next run compares them with the current values.
  S3 compares `--entry-interval`; S5, the trading arguments (PIP_SIZE, TP, SL, lot, maximum simultaneous positions, sudden-move width and number of blocked bars, EOD time);
  and S6, PIP_SIZE and the spread. If the arguments match and the output is newer than the input, the stage skips it. Output with no recorded arguments is recalculated
- **The daily CSVs of the monthly sim and the as-of snapshots of S8 are not rebuilt**: existing ones are skipped regardless of the arguments, so after changing arguments, delete the affected months in `monthly/` and
  `rank/all/snapshots/` before running
- **Sample numbers change between runs**: the synthetic data in `examples/sample/` counts its start date back from the day you generate it, so dates and numbers change from day to day
