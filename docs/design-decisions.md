# Design Decisions

The uncompressed version of the Design Decisions in the [README](../README.md). It records both why each choice was made and why the alternative was not chosen.

## Continuous selection from many candidates, not optimization of a single strategy

If you keep tuning one strategy, you have no way to notice when it stops making a profit. A parameter change may look "better" every time, but you can't tell a real improvement from a fit that happened to suit that period.

This repo does the opposite and assumes that the number of strategy candidates grows. Every time a kind is added to `strategies_md/`, S2–S8 recalculate and rerank all candidates, so they are evaluated against each other in the ranking. The aim is to judge a candidate not by whether it is good or bad in absolute terms but by whether it survives the comparison with the others. The pipeline is not for "finding a good strategy" but for "keeping a state in which deterioration can be detected".

## Splitting the catalog into SPEC.md (idea) and template.py (implementation)

If the catalog held only the machine-readable implementation (`template.py`), the rationale for the parameters and "the markets in which this kind makes no profit" would be lost, and you couldn't reproduce the work half a year later. The idea (`SPEC.md`) alone, on the other hand, can't be the input to automatic generation.

`strategies_md/HOWTO.md` requires each kind to keep the two side by side, and makes 4 sections mandatory in `SPEC.md`: "Idea", "Position in the parent category", "Parameter rationale", and "Weaknesses and caveats". "Position in the parent category" in particular prevents overlap within a category. Without it, kinds with similar hypotheses multiply, and candidates pile up only to be thinned out at the Ban stage.

## Banning with an entry rate filter + Jaccard deduplication (S4)

Expanding `PARAMS_GRID` as a Cartesian product produces many combinations that share an idea and have close parameters. If all of them are ranked together naively, a group of highly correlated candidates occupies the top, and the ranking loses its real diversity.

S4 first rejects candidates with an extreme entry frequency (too many or too few), then looks at how much the entry times of the remaining candidates overlap (Jaccard similarity) and thins out pairs that overlap heavily. The candidates left in the S8 ranking are therefore "winners among candidates that are not alike", and mere coincidences of parameters can't fill the top.

## Ranking cuts off by Recovery Factor and recovery months, then sorts by average pips and t-value (S8)

Ranking by total pips alone lets in candidates with unbearable unrealized losses (a large maximum drawdown). Even if the total profit is high, there is little point in putting a candidate at the top if you couldn't keep running it.

S8 first cuts off by Recovery Factor (total profit ÷ maximum drawdown) and recovery months (maximum drawdown ÷ average profit of profitable months), then sorts the remaining candidates by the average pips per entry over the latest N months and by its t-value (mean ÷ standard error). The idea is to select on "can you keep running it" before "does it make money".

Sorting by average pips alone tends to put candidates with few entries and a few lucky hits at the top. For the same average, the t-value grows with the number of entries, so S8 produces a ranking by t-value, which takes the number of entries into account, alongside the ranking by average pips.

## Splitting each stage (S1b–S8) into an independent CLI

If the pipeline were one script, changing a single parameter would mean rerunning every stage, and the waiting would add up with each check. S1b/S1c (data conversion and feature calculation) in particular don't depend on the parameters, and most of the time you want to change and rerun only S5 (TP/SL judgment).

`core/` implements each stage as an independent CLI, and `bt.py` stays a thin wiring layer that runs them as subprocesses. As a side effect, the output of each stage (`parquet_data/`, `positions/`, `pos_events/`, `rank/`, etc.) remains as files, which you can use to inspect intermediate results and debug.

## The pipeline itself does not import the content of strategies

If `core/` and `lib/` imported the logic of individual strategy kinds directly, every new strategy would require a change to the engine code. Strategies and engine would be tightly coupled, and each addition to the catalog would put the engine's stability at risk.

`s2_gen_strategies` only loads `strategies_md/<kind>/template.py` dynamically and generates `strategies/<kind>/<slug>.py`, so `core/` and `lib/` need to know only the output convention of the generated files (the 3 columns `entry_flag`/`buy_sell`/`trend_dir`). Because the dependency goes one way, you can add any number of strategies without changing the engine.

## Real data and the real catalog are not bundled

`examples/sample/` has only synthetic OHLC data generated with a random walk, and `strategies_md/` has just one textbook dummy kind (`oscillator/rsi_zone`). The live catalog, real data, and results exist only in the private research environment and, by construction, not in this repo.

Verifying the pipeline's mechanism doesn't require real data, so the line between public and private matches what is technically necessary.
