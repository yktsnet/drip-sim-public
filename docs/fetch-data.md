# Getting real data

`core/s1_export_parquet.py` (`bt.py s1b`) reads `*_m5_*.jsonl` under `$DRIP_SIM_DATA/bt_data/`. The format is JSON Lines, one bar per line, with the following keys.

```json
{"time_utc": "2025-01-06T00:00:00Z", "open": 150.0, "high": 150.012, "low": 149.948, "close": 149.967}
```

- `time_utc`: ISO8601、UTC
- `open`/`high`/`low`/`close`: numbers

## Example source

[dukascopy-node](https://github.com/Leo4815162342/dukascopy-node) is an easy way to get M5 FX data without an API key.

```bash
npx dukascopy-node -i eurusd -from 2025-01-01 -to 2025-03-31 -t m5 -f json
```

The column names of the JSON it outputs (`timestamp`/`open`/`high`/`low`/`close`) differ from the schema above, so convert `time_utc` to an ISO8601 string and save it as `$DRIP_SIM_DATA/bt_data/<pair>_m5_<year>.jsonl`. The conversion takes only a script of a few lines, so this repo does not bundle a conversion tool.

You may choose the currency pair and source to suit how you get the data; the pipeline side (`core/`, `lib/`) does not depend on a specific pair.
