"""Shared CLI arguments: overrides for trading parameters such as TP/SL, lot and EOD.

Each stage's run()/main() takes an env dict and reads it through the existing _fv/_iv.
This helper only turns CLI arguments into overrides of that dict and does not touch
the calculation logic. Env vars alone still work (CLI arguments take precedence).
"""
from __future__ import annotations

import argparse

_TRADING_ARGS = [
    ("--pip-size", "PIP_SIZE", float, "price size of 1 pip"),
    ("--tp-pips", "RR_TP_PIPS", float, "take-profit pips"),
    ("--sl-pips", "RR_SL_PIPS", float, "stop-loss pips"),
    ("--max-entries", "MAX_ENTRIES_PER_STRAT", int, "maximum simultaneous positions per strategy"),
    ("--abn-burst-pips", "ABN_BURST_HL_PIPS", float, "high-low range that counts as a sudden move"),
    ("--abn-forward-block-bars", "ABN_FORWARD_BLOCK_BARS", int, "number of bars with no new entries after a sudden move"),
]

_OPTIONAL_ARGS = {
    "spread": ("--spread-pips", "SPREAD_PIPS", float, "spread in pips"),
    "lot": ("--lot", "LOT_PER_ENTRY", float, "lot per entry"),
    "eod": ("--eod-utc", "EOD_UTC", str, "forced close time, UTC HH:MM"),
}


def _dest(flag: str) -> str:
    return flag.lstrip("-").replace("-", "_")


def add_trading_args(
    parser: argparse.ArgumentParser, *, spread: bool = False, lot: bool = False, eod: bool = False
) -> None:
    """Add the shared trading parameters such as TP/SL as CLI arguments. Those not given stay None,
    so the env var (or built-in default) applies."""
    for flag, env_key, typ, help_ in _TRADING_ARGS:
        parser.add_argument(flag, type=typ, default=None, help=f"{help_} (env: {env_key})")
    for name, enabled in (("spread", spread), ("lot", lot), ("eod", eod)):
        if enabled:
            flag, env_key, typ, help_ = _OPTIONAL_ARGS[name]
            parser.add_argument(flag, type=typ, default=None, help=f"{help_} (env: {env_key})")


def apply_env_overrides(env: dict, args: argparse.Namespace) -> dict:
    """Return a new env dict with only the flags given on the command line overridden."""
    env = dict(env)
    all_args = _TRADING_ARGS + list(_OPTIONAL_ARGS.values())
    for flag, env_key, _typ, _help in all_args:
        val = getattr(args, _dest(flag), None)
        if val is not None:
            env[env_key] = str(val)
    return env
