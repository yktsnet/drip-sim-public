# Design Decisions

The full text of the decisions, without compressing Design Decisions of the [README](../README.md). It lets you follow not only "why it was done this way" but also "why the alternative was not chosen".

## Continuous selection from many candidates, not optimization of a single strategy

If you keep tuning one strategy, you have no way to notice when it stops making a profit. Even if it looks "better" every time you change a parameter, you cannot tell whether that is a real improvement or it merely happened to fit that period.

This repo does the opposite and assumes that strategy candidates increase. Every time a kind is added to `strategies_md/`, S2–S8 recalculate and rerank all candidates, and the candidates are evaluated relative to each other in the ranking. The aim is to judge not by whether one candidate is good or bad in absolute terms but by whether it survives in comparison with the others. This is a pipeline not for "finding a good strategy" but for "keeping a state in which deterioration can be detected".

## Splitting the catalog into SPEC.md (idea) and template.py (implementation)

If only the machine-readable implementation (`template.py`) were the catalog, the rationale of the parameters and "the markets in which this kind makes no profit" would be lost, and it could not be reproduced when looked at half a year later. Conversely, the idea (`SPEC.md`) alone cannot be the input of automatic generation.

`strategies_md/HOWTO.md` sets the convention of placing these two side by side for each kind, and makes 4 sections mandatory in `SPEC.md`: "Idea", "Position in the parent category", "Parameter rationale" and "Weaknesses and caveats". "Position in the parent category" in particular is there to prevent overlap within a category; without it, kinds with similar hypotheses multiply, and candidates that only get thinned out at the Ban stage pile up.

## Banning with an entry rate filter + Jaccard deduplication (S4)

The Cartesian product expansion of `PARAMS_GRID` produces many combinations with the same idea and close parameters. If all of them are naively ranked together, a group of highly correlated candidates occupies the top, and the ranking loses its real diversity.

S4 first rejects candidates with an extreme entry frequency (too many / too few), then looks at the overlap of entry timing between the remaining candidates (Jaccard similarity) and thins out the pairs with a high overlap. As a result, the candidates that remain in the S8 ranking are "winners among candidates that are not alike", which prevents mere coincidences of parameters from occupying the top.

## Ranking cuts off by Recovery Factor and recovery months, then sorts by average pips and t-value (S8)

Ranking by total pips alone lets in candidates whose unrealized losses are unbearable (candidates with a large maximum drawdown). Even if the total profit is high, there is little point in placing at the top a candidate that cannot be endured in operation.

S8 first cuts off by Recovery Factor (total profit ÷ maximum drawdown) and recovery months (maximum drawdown ÷ average profit of profitable months), then sorts the remaining candidates by the average pips per entry over the latest N months and by its t-value (mean ÷ standard error). The idea is to make "can it be endured and continued in operation" a selection condition before "does it make money".

Sorting by average pips alone tends to put candidates with few entries that hit by chance at the top. For the same average, the t-value grows as entries increase, so alongside the ranking by average pips, a ranking by t-value, which takes the number of entries into account, is also produced.

## Splitting each stage (S1b–S8) into an independent CLI

If the pipeline were one script, changing a single parameter would require rerunning every stage, and the waiting time would pile up with each verification. S1b/S1c (data conversion and feature calculation) in particular do not depend on the parameters, and in most cases you want to run with only S5 (TP/SL judgment) changed.

`core/` implements each stage as an independent CLI, and `bt.py` stays a thin wiring layer that bundles them as subprocesses. As a side effect, the output of each stage (`parquet_data/`, `positions/`, `pos_events/`, `rank/`, etc.) remains as files, which can also be used to inspect intermediate results and debug.

## The pipeline itself does not import the content of strategies

If `core/` and `lib/` were designed to import the logic of individual strategy kinds directly, every added strategy would require a change to the engine code. Strategies and engine would then be tightly coupled, and the risk of growing the catalog would spread to the stability of the engine.

`s2_gen_strategies` only loads `strategies_md/<kind>/template.py` dynamically and generates `strategies/<kind>/<slug>.py`, and the `core/` and `lib/` side needs to know only the output convention of the generated files (the 3 columns `entry_flag`/`buy_sell`/`trend_dir`). Thanks to this one-way dependency, no change to the engine is needed however many strategies are added.

## Real data and the real catalog are not bundled

`examples/sample/` has only synthetic OHLC data generated with a random walk, and `strategies_md/` has just one textbook dummy kind (`oscillator/rsi_zone`). The live catalog, real data and results exist only in the private research environment and structurally do not exist in this repo.

Real data is not needed to verify the mechanism of the pipeline, so the line between public and private matches what is technically necessary.
