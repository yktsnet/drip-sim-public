from pathlib import Path

import lib.env_paths as env_paths


# Guarantee: get_backtest_data_root() returns ~/drip_sim_data if the environment variable DRIP_SIM_DATA is unset.
def test_default_data_root_is_under_home(monkeypatch):
    monkeypatch.delenv("DRIP_SIM_DATA", raising=False)
    assert env_paths.get_backtest_data_root() == Path.home() / "drip_sim_data"


# Guarantee: get_backtest_data_root() returns the value of DRIP_SIM_DATA if it is set.
def test_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    assert env_paths.get_backtest_data_root() == tmp_path


# Guarantee: get_backtest_data_root() returns ~/drip_sim_data if DRIP_SIM_DATA is whitespace only.
def test_env_whitespace_only_falls_back_to_default(monkeypatch):
    """If DRIP_SIM_DATA is only whitespace, it is treated as the default (~/drip_sim_data)."""
    monkeypatch.setenv("DRIP_SIM_DATA", "   ")
    assert env_paths.get_backtest_data_root() == Path.home() / "drip_sim_data"


# Guarantee: get_bt_data_root() returns bt_data directly under get_backtest_data_root().
# Guarantee: get_parquet_root() returns parquet_data directly under get_backtest_data_root().
# Guarantee: get_strategies_root() returns strategies directly under get_backtest_data_root().
# Guarantee: get_logs_root() returns logs directly under get_backtest_data_root().
def test_derived_paths_compose_under_data_root(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    assert env_paths.get_bt_data_root() == tmp_path / "bt_data"
    assert env_paths.get_parquet_root() == tmp_path / "parquet_data"
    assert env_paths.get_strategies_root() == tmp_path / "strategies"
    assert env_paths.get_logs_root() == tmp_path / "logs"


# Guarantee: get_import_root() returns import/ directly under the repository.
def test_import_root_is_repo_import_dir():
    app_root = Path(__file__).resolve().parents[1]
    assert env_paths.get_import_root() == app_root / "import"


# Guarantee: ensure_dirs() creates all of get_backtest_data_root() and bt_data, parquet_data, strategies and logs directly under it.
def test_ensure_dirs_creates_all(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    env_paths.ensure_dirs()
    for sub in ["", "bt_data", "parquet_data", "strategies", "logs"]:
        assert (tmp_path / sub).is_dir()


# Guarantee: get_import_root() is not affected by DRIP_SIM_DATA.
def test_import_root_ignores_drip_sim_data(monkeypatch, tmp_path):
    app_root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    assert env_paths.get_import_root() == app_root / "import"
