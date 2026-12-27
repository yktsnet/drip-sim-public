from pathlib import Path

import pytest

import core.s2_gen_strategies as s2


# Guarantee: S2 _expand_grid returns the Cartesian product of the parameter grid as a list of dicts.
def test_expand_grid_cartesian_product():
    out = s2._expand_grid({"a": [1, 2], "b": [10]})
    assert out == [{"a": 1, "b": 10}, {"a": 2, "b": 10}]


# Guarantee: S2 _make_slug builds the slug with the keys arranged in sorted order.
# Guarantee: S2 _vstr returns a string with the decimal point of a floating-point number replaced by p (2.0 → "2p0", 1.25 → "1p25").
def test_make_slug_sorts_keys_and_formats_floats():
    slug = s2._make_slug({"b": 1.5, "a": 20})
    assert slug == "a20_b1p5"


# Guarantee: S2 _vstr returns a string with the decimal point of a floating-point number replaced by p (2.0 → "2p0", 1.25 → "1p25").
# Guarantee: S2 _vstr converts an integer to a string as is.
def test_vstr_formats_float_without_trailing_zeros():
    assert s2._vstr(2.0) == "2p0"
    assert s2._vstr(1.25) == "1p25"
    assert s2._vstr(14) == "14"


# Guarantee: S2 main expands PARAMS_GRID of the template.py of each kind in strategies_md/ and generates strategies/<kind>/<slug>.py for each combination.
# Guarantee: S2 main writes SLUG and PARAMS into the generated files.
def test_main_generates_one_file_per_grid_combo(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    s2.main()

    strategies_root = tmp_path / "strategies"
    generated = sorted((strategies_root / "rsi_zone").glob("*.py"))
    # rsi_period in {14,21} x distance_from_mid in {20,25,30} = 6 combos
    assert len(generated) == 6

    out = capsys.readouterr().out
    assert "created=6" in out
    assert "kept=0" in out

    sample = generated[0].read_text()
    assert "SLUG = " in sample
    assert "PARAMS = " in sample


# Guarantee: S2 main does not regenerate existing files when rerun with the same input (created=0, kept=N, updated=0, deleted=0).
def test_main_second_run_keeps_everything(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    s2.main()
    capsys.readouterr()
    s2.main()
    out = capsys.readouterr().out
    assert "kept=6" in out
    assert "created=0" in out
    assert "updated=0" in out
    assert "deleted=0" in out


# Guarantee: S2 main deletes files that are no longer to be generated (including ones placed by hand).
def test_main_deletes_stray_files_not_in_desired_set(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    s2.main()
    capsys.readouterr()

    strategies_root = tmp_path / "strategies"
    stray = strategies_root / "rsi_zone" / "stray_leftover.py"
    stray.write_text("# leftover\n")

    s2.main()
    out = capsys.readouterr().out
    assert "deleted=1" in out
    assert not stray.exists()


# Guarantee: S2 main does not corrupt an existing strategy file even if an exception occurs during writing.
def test_main_write_failure_leaves_existing_strategy_file_untouched(monkeypatch, tmp_path):
    """main() writes to .tmp and then calls os.replace (atomic write contract, CLAUDE.md),
    so existing strategy files are not left broken even if an exception occurs while writing."""
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    s2.main()

    strategies_root = tmp_path / "strategies" / "rsi_zone"
    target = sorted(strategies_root.glob("*.py"))[0]
    stale_content = target.read_text() + "\n# stale marker\n"
    target.write_text(stale_content)

    monkeypatch.setattr(
        Path, "write_text",
        lambda self, *a, **k: (_ for _ in ()).throw(OSError("disk full")),
    )

    with pytest.raises(OSError):
        s2.main()

    assert target.read_text() == stale_content


# Guarantee: S2 main does not generate combinations whose required features are not in feature_registry.yaml.
def test_main_skips_combos_with_missing_required_features(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))

    # Point the feature registry lookup at a temp dir with no features declared,
    # so every rsi_zone combo's required_features (rsiN) is unavailable.
    empty_import_root = tmp_path / "import_empty"
    empty_import_root.mkdir()
    (empty_import_root / "feature_registry.yaml").write_text("precompute: []\n")
    monkeypatch.setattr(s2, "get_import_root", lambda: empty_import_root)

    s2.main()
    out = capsys.readouterr().out
    assert "desired=0" in out
    assert "skipped=6" in out
