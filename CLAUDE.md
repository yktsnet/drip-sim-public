# drip-sim

## Identity (One-sentence Definition)

Generic part = the S1b–S8 backtest pipeline that searches across many strategy candidates and keeps selecting them by entry rate, DD and Recovery Factor.
Specific part = the real catalog of strategy kinds, the live parameters and the results (only the conventions of `strategies_md/` are public; its only content is one dummy kind).

This repo mirrors only the pipeline mechanism of a private research repo. Make changes on the private side; do not work here directly.

It is meant to be cloned as a reference for the verification framework and method; the answers (the content of the strategies) are kept outside the repo. It is not distributed as a package (PyPI), because no real users would `pip import` this repo.

## Invariants

- Do not put a domain edge (concrete strategy logic) in `core/` or `lib/`. The content of strategies exists only in the kinds under `strategies_md/`.
- Put only a textbook dummy kind (`oscillator/rsi_zone`) in `strategies_md/`. Do not bring in the real catalog, live parameters or results.
- The pipeline itself (`core/`, `lib/`, `bt.py`) does not import the content of individual strategy kinds (a one-way dependency in which `s2_gen_strategies` loads `template.py` dynamically).
- File writes are atomic. Resolve paths through `lib/env_paths`; do not hardcode them. For details, follow "Scope" in README.md.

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

`bt.py` wires these together. Each stage can be run on its own as `core/<stage>.py`, and `bt.py <stage>` is a thin wrapper that starts a subprocess. `strategies_md/` is referenced only one way from `core/` and `lib/`, and the pipeline itself never knows the content of individual strategy kinds.

## Conventions

- All path resolution goes through `lib/env_paths`. `bt_data/`, `parquet_data/`, `strategies/` and `logs/` are derived from `DRIP_SIM_DATA` (default `~/drip_sim_data`). Do not hardcode them.
- File writes are basically atomic (write to `.tmp`, then `os.replace`). An interruption must not leave broken output.
- `import/feature_registry.yaml` is a fixed file written by hand. It is not generated or overwritten automatically. It is the single source of truth for the features S1c bakes in and for the dependency check of S2.
- The feature functions in `lib/features.py` are right-aligned (the value at time t uses only data up to t), and column names are the indicator name + parameters in snake notation (e.g. `rsi14`, `bb_upper_20_2p0`). State the naming rule in the docstring of each function.
- A strategy's `template.py` imports only the standard library + pandas/numpy, and must not read external configuration files or generate `PARAMS_GRID` dynamically (constraints in `strategies_md/HOWTO.md`). S2 reads only `template.py`; `SPEC.md` is for people.
- `apply_entry_flag` must write 3 columns: `entry_flag`(bool)/`buy_sell`('BUY'/'SELL'/pd.NA)/`trend_dir`('UP'/'DOWN'/pd.NA). One function handles both BUY and SELL, and if both conditions hold on the same bar, it makes them mutually exclusive.
- Entries are shifted by one bar and taken on the next bar (to avoid look-ahead bias). The pipeline also handles forced EOD closing.
- Tests correspond one to one: `tests/test_{module}.py` to `core/{module}.py` / `lib/{module}.py`. They use pytest and synthetic data only, with no dependency on real data, the network, or a specific execution environment.
- Each stage script can be run on its own as `core/<name>.py` (`python3 core/s5_position_engine.py --help`). `bt.py` only bundles them as subprocesses and holds no logic.

## Guarantees

Each promise made by the functions and CLI of `lib/`, `core/` and `bt.py`, and by the columns and values of the files they write (parquet, yaml, csv), is written as `# Guarantee: <one English sentence>` right before the test that holds it. Internal processing that cannot be observed from outside (even if a test calls it directly), the appearance of the interactive menu, and operations checked by hand are not guarantees.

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

If dependencies such as pandas and pyarrow are not in the environment:

```bash
nix-shell -p "python3.withPackages(ps: with ps; [pandas numpy pyarrow pyyaml pytest])" --run "PYTHONPATH=. pytest -q"
```
