from pathlib import Path
from typing import Dict, List, Set, Any

from lib.yaml_loader import load_yaml


def load_feature_registry(path: Path) -> Dict[str, Any]:
    data = load_yaml(path) or {}
    if "precompute" not in data:
        data["precompute"] = []
    if "runtime_only" not in data:
        data["runtime_only"] = []
    return data


def _row_name(row: Any) -> str:
    """Take the feature name out of one entry of precompute/runtime_only.
    import/feature_registry.yaml is a plain list of strings (`- rsi14`).
    The dict form (`- name: rsi14`) is also accepted for backward compatibility."""
    if isinstance(row, dict):
        return str(row.get("name", "")).strip()
    return str(row).strip()


def available_feature_names(path: Path) -> Set[str]:
    data = load_feature_registry(path)
    out = set()
    for row in data.get("precompute", []):
        name = _row_name(row)
        if name:
            out.add(name)
    for row in data.get("runtime_only", []):
        name = _row_name(row)
        if name:
            out.add(name)
    return out


def precompute_specs(path: Path) -> List[Dict[str, Any]]:
    data = load_feature_registry(path)
    return list(data.get("precompute", []))
