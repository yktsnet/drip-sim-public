# strategies_md guide

Management conventions of the strategy catalog. All files under this directory follow this document.

---

## 1. Position

`strategies_md/` is the **source of truth for the strategy specifications** of the backtest pipeline. For each kind, the "idea (SPEC.md)" and the "implementation (template.py)" are placed side by side. `core/s2_gen_strategies.py` reads `template.py`, expands `PARAMS_GRID` as a Cartesian product, and generates `$DRIP_SIM_DATA/strategies/<kind>/<slug>.py`.

---

## 2. Directory layout

```
strategies_md/
├── HOWTO.md                       ← this document
└── <category>/
    └── <kind>/
        ├── SPEC.md
        └── template.py
```

---

## 3. Responsibility of each file

| File | Role | Machine-readable |
|---|---|---|
| `HOWTO.md` | Conventions of the whole catalog (this document) | × |
| `<kind>/SPEC.md` | Idea, position, rationale and weaknesses of each kind | × |
| `<kind>/template.py` | Machine-readable implementation (PARAMS_GRID + functions) | ○ |

`s2_gen_strategies.py` reads only `template.py`.

---

## 4. Naming rules

| Target | Rule | Example |
|---|---|---|
| Category name | snake_case, singular | `oscillator`, `price_action` |
| kind name | snake_case | `rsi_zone`, `ma_cross` |
| Directory name | Exactly matches the kind name | `rsi_zone/` |
| File name | Fixed | `SPEC.md`, `template.py` |
| strategy.py slug (generated) | `<key1><val1>_<key2><val2>` (ascending order of keys) | `distance_from_mid20_rsi_period14.py` |
| Strategy ID (generated) | `<kind>__<slug>` | `rsi_zone__distance_from_mid20_rsi_period14` |

---

## 5. template.py specification

Imported by `s2_gen_strategies.py`. **Valid as pure Python**. Placeholder string substitution is not used.

### Required symbols

```python
KIND: str                    # = directory name
CATEGORY: str                # parent category name
DESCRIPTION: str             # one-line description
PARAMS_GRID: dict[str, list] # source of the Cartesian product expansion

def required_features(params: dict) -> list[str]: ...
def apply_indicators(df, params: dict): ...
def apply_entry_flag(df, params: dict): ...
```

### Output convention of apply_entry_flag

To stay compatible with `core/s3_calc_positions.py` onward, write the following 3 columns.

| Column | Type | Meaning |
|---|---|---|
| `entry_flag` | bool | Entry holds |
| `buy_sell` | `'BUY'` / `'SELL'` / `pd.NA` | Direction |
| `trend_dir` | `'UP'` / `'DOWN'` / `pd.NA` | Market context |

- Handle both BUY and SELL in one function
- If the conditions of both directions hold in the same bar, make them mutually exclusive inside `apply_entry_flag`
- The function writes the columns to df destructively and returns df

### Constraints

- Import only the standard library + `pandas`, `numpy`
- Referring to external configuration files is prohibited (such as loading yaml)
- Write `PARAMS_GRID` directly as a dict literal (dynamic generation prohibited)
- The values of the lists must be literals that can be resolved statically

### Skeleton

```python
"""
<kind> - <DESCRIPTION>

See SPEC.md for the detailed idea.
"""
import pandas as pd
import numpy as np

KIND = "rsi_zone"
CATEGORY = "oscillator"
DESCRIPTION = "Reversal in the zone where RSI is away from neutral"

PARAMS_GRID = {
    "rsi_period": [14, 21],
    "distance_from_mid": [20, 25, 30],
}


def required_features(params: dict) -> list[str]:
    return [f"rsi{params['rsi_period']}"]


def apply_indicators(df, params: dict):
    return df


def apply_entry_flag(df, params: dict):
    df["entry_flag"] = False
    df["buy_sell"] = pd.NA
    df["trend_dir"] = pd.NA

    rsi_period = params["rsi_period"]
    distance = params["distance_from_mid"]
    v = df[f"rsi{rsi_period}"]
    upper = 50 + distance
    lower = 50 - distance

    sell = v >= upper
    buy = v <= lower

    df.loc[sell, "entry_flag"] = True
    df.loc[sell, "buy_sell"] = "SELL"
    df.loc[sell, "trend_dir"] = "UP"

    df.loc[buy, "entry_flag"] = True
    df.loc[buy, "buy_sell"] = "BUY"
    df.loc[buy, "trend_dir"] = "DOWN"

    return df
```

(This `rsi_zone` skeleton is a textbook dummy implementation, placed as is in `strategies_md/oscillator/rsi_zone/`)

---

## 6. SPEC.md specification

### Required sections (these 4 only)

```markdown
# <kind>

## Idea
What this kind tries to capture. The market hypothesis behind it.

## Position in the parent category
How it differs from the sibling kinds under the same <category>/. Whether it overlaps with them.
This is where MECE within the category is ensured.

## Parameter rationale
Why each axis and each value of PARAMS_GRID was chosen.

## Weaknesses and caveats
Markets in which this kind makes no profit, false detection patterns, operational cautions.
```

---

## 7. Parameter design guideline

- **Number of axes**: at most 3
- **Number of values per axis**: 2–3
- **Number of strategies per kind**: 4–6 as a guide, at most 8
- **How to decide values**: prefer **spread of meaning** (rationale-based, such as standard value, noise-reduced version, strict version) over even spacing (three evenly spaced points such as 8/14/21)
- Always write the rationale of the values in `## Parameter rationale` of SPEC.md

Narrowing the values avoids going down together better than adding axes.

---

## 8. Review points

- [ ] `template.py` can be imported as python (no syntax errors)
- [ ] All required symbols (`KIND, CATEGORY, DESCRIPTION, PARAMS_GRID` + 3 functions) exist
- [ ] `KIND` matches the directory name
- [ ] `CATEGORY` matches the parent directory name
- [ ] `apply_entry_flag` writes the 3 columns (`entry_flag, buy_sell, trend_dir`)
- [ ] The conditions of both BUY and SELL are written (not fixed to one side)
- [ ] The return value of `required_features` exists in precompute of `import/feature_registry.yaml`
- [ ] The rationale of the values of each axis of PARAMS_GRID is written in SPEC.md
- [ ] SPEC.md has `## Position in the parent category`, and the differentiation from sibling kinds is described

---

## 9. Terms

| Term | Meaning |
|---|---|
| kind | Type of strategy (e.g. rsi_zone) |
| parameter | A variable moved within one kind (e.g. rsi_period=14) |
| strategy | kind × one combination of parameters |
| grid | PARAMS_GRID. The list of values of each axis |
| Cartesian product expansion | Enumerating the parameter combinations from the grid |
| slug | The file name composed of the parameter values |
| strategy.py | The individual files s2 generates after the Cartesian product expansion |
