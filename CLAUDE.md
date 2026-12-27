# drip-sim

## Identity (One-sentence Definition)

Generic part = the S1b–S8 backtest pipeline that searches across many strategy candidates and keeps selecting them by entry rate, DD and Recovery Factor.
Specific part = the real catalog of strategy kinds, the live parameters and the results (only the conventions of `strategies_md/` are public; its content is one dummy kind).

This repo is a copy that reflects only the mechanism of the pipeline from a private research repo. Changes are made on the private side; do not work directly here.

It is a reference to clone that shows the framework and method of verification, and the answers (the content of the strategies) are kept outside the repo. It is not distributed as a package (PyPI), because there are no real users who would `pip import` this repo.

## Invariants

- Do not put a domain edge (concrete strategy logic) in `core/` or `lib/`. The content of strategies exists only in the kinds under `strategies_md/`.
- Put only a textbook dummy kind (`oscillator/rsi_zone`) in `strategies_md/`. Do not bring in the real catalog, live parameters or results.
- The pipeline itself (`core/`, `lib/`, `bt.py`) does not import the content of individual strategy kinds (a one-way dependency in which `s2_gen_strategies` loads `template.py` dynamically).
- File writes are atomic. Path resolution goes through `lib/env_paths`, and hardcoding is prohibited. For details, follow "Scope" in README.md.

## Data flow

```
JSONL bars ──s1_export_parquet──▶ parquet(year=YYYY/MM.parquet)
                                        │
                          s1_enrich_parquet (bake in features)
                                        │
        strategies_md/<kind>/template.py ──s2_gen_strategies──▶ strategies/<kind>/<slug>.py
                                        │
                          s3_calc_positions（entry_flag/buy_sell/trend_dir）
                                        │
                          s4_ban_build (entry rate + deduplication)
                                        │
                          s5_position_engine (TP/SL/EOD judgment)
                                        │
                          s6_position_pips (add pips_net)
                                        │
                          s7_position_summary (monthly/quarterly/yearly)
                                        │
                          s8_strategy_rank (DD filter + ranking)
```

`bt.py` is the layer that wires the above. Each stage can be run on its own as `core/<stage>.py`, and `bt.py <stage>` is a thin wrapper that starts a subprocess. `strategies_md/` is referenced only one way from `core/` and `lib/`, and the pipeline itself never knows the content of individual strategy kinds.

## Conventions

- All path resolution goes through `lib/env_paths`. `bt_data/`, `parquet_data/`, `strategies/` and `logs/` are derived from `DRIP_SIM_DATA` (default `~/drip_sim_data`). Hardcoding is prohibited.
- File writes are basically atomic (write to `.tmp`, then `os.replace`). Do not leave broken output when interrupted.
- `import/feature_registry.yaml` is a fixed file written by hand. It is not generated or overwritten automatically. It is the single source of truth for the features S1c bakes in and for the dependency check of S2.
- The feature functions in `lib/features.py` are right-aligned (the value at time t uses only data up to t), and column names are the indicator name + parameters in snake notation (e.g. `rsi14`, `bb_upper_20_2p0`). State the naming rule in the docstring of each function.
- A strategy's `template.py` imports only the standard library + pandas/numpy, and referring to external configuration files or generating `PARAMS_GRID` dynamically is prohibited (constraints in `strategies_md/HOWTO.md`). S2 reads only `template.py`; `SPEC.md` is a document for people.
- The contract of `apply_entry_flag` is to write the 3 columns `entry_flag`(bool)/`buy_sell`('BUY'/'SELL'/pd.NA)/`trend_dir`('UP'/'DOWN'/pd.NA). Both BUY and SELL are handled in one function, and if both conditions hold in the same bar, they are made mutually exclusive here.
- Entries are judged with a one-bar shift, on the next bar (to avoid look-ahead bias). Forced EOD closing is also on the pipeline side.
- Tests correspond one to one: `tests/test_{module}.py` to `core/{module}.py` / `lib/{module}.py`. pytest, using only synthetic data and not depending on real data, the network or a specific execution environment.
- Each stage script can be run on its own as `core/<name>.py` (`python3 core/s5_position_engine.py --help`). `bt.py` only bundles them as subprocesses and holds no logic.

## Guarantees

What the functions and CLI of `lib/`, `core/` and `bt.py`, and the columns and values of the files they write (parquet, yaml, csv), promise is written as `# Guarantee: <one English sentence>` right before the test that holds it. Internal processing that cannot be observed from outside (even if a test calls it directly), the appearance of the interactive menu, and operations checked by hand are not guarantees.

- Before adding, changing or removing a guarantee, put the English sentence and its Japanese translation in the issue's 保証 section and get the user's approval
- After editing the comments, regenerate `docs/guarantees.md` with `python3 .claude/scripts/guarantees.py list --write`. Do not edit it by hand
- Before committing, run `python3 .claude/scripts/guarantees.py changed` and ask the user about any existing guarantee it reports that was not approved

## Commands

```bash
# Install the dependencies
pip install -r requirements.txt

# Generate the synthetic sample data and run through the whole pipeline
python3 examples/sample/generate_data.py
DRIP_SIM_DATA=/tmp/drip-sim-demo python3 bt.py all
```

## Verification

```bash
PYTHONPATH=. pytest -q
```

If pandas/pyarrow etc. are not in the environment:

```bash
nix-shell -p "python3.withPackages(ps: with ps; [pandas numpy pyarrow pyyaml pytest])" --run "PYTHONPATH=. pytest -q"
```
