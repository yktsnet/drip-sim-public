import lib.feature_registry as feature_registry


# Guarantee: load_feature_registry(path) fills in precompute or runtime_only as an empty list if the key is missing.
def test_load_feature_registry_fills_missing_sections(tmp_path):
    p = tmp_path / "registry.yaml"
    p.write_text("precompute:\n  - name: rsi14\n", encoding="utf-8")
    data = feature_registry.load_feature_registry(p)
    assert data["precompute"] == [{"name": "rsi14"}]
    assert data["runtime_only"] == []

    p2 = tmp_path / "registry_only_runtime.yaml"
    p2.write_text("runtime_only:\n  - name: session\n", encoding="utf-8")
    data2 = feature_registry.load_feature_registry(p2)
    assert data2["precompute"] == []
    assert data2["runtime_only"] == [{"name": "session"}]


# Guarantee: available_feature_names(path) returns the set combining the feature names of precompute and runtime_only.
def test_available_feature_names_union_of_both_sections(tmp_path):
    p = tmp_path / "registry.yaml"
    p.write_text(
        "precompute:\n"
        "  - name: rsi14\n"
        "  - name: ema9\n"
        "runtime_only:\n"
        "  - name: session\n",
        encoding="utf-8",
    )
    names = feature_registry.available_feature_names(p)
    assert names == {"rsi14", "ema9", "session"}


# Guarantee: available_feature_names(path) ignores a name that is an empty string.
def test_available_feature_names_ignores_blank_names(tmp_path):
    p = tmp_path / "registry.yaml"
    p.write_text("precompute:\n  - name: ''\n  - name: rsi14\n", encoding="utf-8")
    assert feature_registry.available_feature_names(p) == {"rsi14"}


# Guarantee: available_feature_names(path) also accepts a list whose elements are plain strings.
def test_available_feature_names_accepts_plain_string_list(tmp_path):
    """Accepts the real format of import/feature_registry.yaml (a plain list of strings)."""
    p = tmp_path / "registry.yaml"
    p.write_text("precompute:\n  - rsi14\n  - ema9\n", encoding="utf-8")
    assert feature_registry.available_feature_names(p) == {"rsi14", "ema9"}


# Guarantee: precompute_specs(path) returns each row of precompute as a dict as is, including the fields other than name.
def test_precompute_specs_returns_raw_rows(tmp_path):
    p = tmp_path / "registry.yaml"
    p.write_text("precompute:\n  - name: rsi14\n    period: 14\n", encoding="utf-8")
    specs = feature_registry.precompute_specs(p)
    assert specs == [{"name": "rsi14", "period": 14}]
