import os
import sys
import time
from pathlib import Path

import bt


# Guarantee: Each stage name in STAGES of bt points to a script file that actually exists under core/.
def test_stage_scripts_exist():
    """The script each entry of STAGES points to exists in core/ (detects leftovers)."""
    core = Path(__file__).resolve().parents[1] / "core"
    for name, script in bt.STAGES.items():
        assert (core / script).exists(), f"stage {name!r} -> core/{script} not found"


# Guarantee: PIPELINE_ORDER of bt is the fixed order ["s1b", "s1c", "s2", "s3", "s4", "s5", "s6", "s7", "s8"].
# Guarantee: PIPELINE_ORDER of bt is a subset of the keys of STAGES.
def test_pipeline_order_is_s1b_through_s8():
    assert bt.PIPELINE_ORDER == ["s1b", "s1c", "s2", "s3", "s4", "s5", "s6", "s7", "s8"]
    assert set(bt.PIPELINE_ORDER) <= set(bt.STAGES)


# Guarantee: Concatenating PHASES of bt (the phase split of bt flow) from the start exactly matches PIPELINE_ORDER.
def test_phases_cover_pipeline_order_exactly():
    """PHASES (the phases of bt flow) divides the stages of PIPELINE_ORDER with nothing missing or extra."""
    flattened = [name for _, stages in bt.PHASES for name in stages]
    assert flattened == bt.PIPELINE_ORDER


# Guarantee: Calling bt without arguments prints usage containing stages: to stdout and returns exit code 0.
def test_no_args_prints_help_and_exits_0(capsys):
    rc = bt.main([])
    assert rc == 0
    assert "stages:" in capsys.readouterr().out


# Guarantee: Passing bt a stage name that is not in STAGES prints unknown stage to stderr and returns exit code 2.
def test_unknown_stage_exits_2(capsys):
    rc = bt.main(["s99"])
    assert rc == 2
    assert "unknown stage" in capsys.readouterr().err


# Guarantee: Passing extra arguments to bt all prints does not forward extra args to stderr and returns exit code 2.
def test_all_rejects_extra_args(capsys):
    rc = bt.main(["all", "--foo"])
    assert rc == 2
    assert "does not forward extra args" in capsys.readouterr().err


# Guarantee: bt all aborts as soon as any stage returns a non-zero exit code, and does not run the subsequent stages.
def test_all_aborts_on_first_stage_failure(monkeypatch):
    calls = []

    def fake_run_stage(name, extra_args):
        calls.append(name)
        return 1 if name == "s3" else 0

    monkeypatch.setattr(bt, "_run_stage", fake_run_stage)
    rc = bt.main(["all"])

    assert rc == 1
    assert calls == ["s1b", "s1c", "s2", "s3"]


# Guarantee: Passing extra arguments to bt flow prints does not take extra args to stderr and returns exit code 2.
def test_flow_rejects_extra_args(capsys):
    rc = bt.main(["flow", "--foo"])
    assert rc == 2
    assert "does not take extra args" in capsys.readouterr().err


# Guarantee: bt flow returns exit code 0 on the input q without running anything.
def test_flow_quit_immediately_runs_nothing(monkeypatch):
    monkeypatch.setattr(bt, "_run_stage", lambda name, extra: (_ for _ in ()).throw(AssertionError("should not run")))
    monkeypatch.setattr("builtins.input", lambda prompt="": "q")
    rc = bt.main(["flow"])
    assert rc == 0


# Guarantee: bt flow prints Invalid choice for input other than a phase number, v, q and quit, and returns to the menu.
def test_flow_invalid_choice_then_quit(monkeypatch, capsys):
    responses = iter(["9", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))
    rc = bt.main(["flow"])
    assert rc == 0
    assert "Invalid choice" in capsys.readouterr().out


# Guarantee: bt flow, if the confirmation for the selected phase is answered n, prints Skipped. without running the phase.
def test_flow_declining_confirmation_skips_phase(monkeypatch, capsys):
    responses = iter(["1", "n", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))
    monkeypatch.setattr(bt, "_run_stage", lambda name, extra: (_ for _ in ()).throw(AssertionError("should not run")))
    rc = bt.main(["flow"])
    assert rc == 0
    assert "Skipped." in capsys.readouterr().out


# Guarantee: bt flow, if the confirmation for the selected phase is answered y, runs the stages in the phase in order.
def test_flow_runs_selected_phase_stages_in_order(monkeypatch):
    calls = []
    monkeypatch.setattr(bt, "_run_stage", lambda name, extra: calls.append((name, extra)) or 0)
    responses = iter(["2", "y", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))
    rc = bt.main(["flow"])
    assert rc == 0
    assert calls == [("s2", []), ("s3", []), ("s4", [])]


# Guarantee: bt flow asks for TP/SL pips input before running the Position engine phase.
# Guarantee: bt flow passes the entered TP/SL pips to the stages as --tp-pips/--sl-pips.
def test_flow_position_engine_phase_prompts_for_tp_sl(monkeypatch):
    calls = []
    monkeypatch.setattr(bt, "_run_stage", lambda name, extra: calls.append((name, extra)) or 0)
    responses = iter(["3", "y", "40", "15", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))
    rc = bt.main(["flow"])
    assert rc == 0
    assert calls == [("s5", ["--tp-pips", "40", "--sl-pips", "15"])]


# Guarantee: v in bt flow calls _view_results.
def test_flow_view_results_menu_entry(monkeypatch):
    calls = []
    monkeypatch.setattr(bt, "_view_results", lambda: calls.append("viewed"))
    responses = iter(["v", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))
    rc = bt.main(["flow"])
    assert rc == 0
    assert calls == ["viewed"]


# Guarantee: bt _run_stage, when s8 succeeds with exit code 0, copies rank/all/*.csv to rank/all/history/<timestamp>/.
def test_run_stage_archives_rank_output_after_s8_success(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    rank_all = tmp_path / "rank" / "all"
    rank_all.mkdir(parents=True)
    (rank_all / "rank_by_pips_avg.csv").write_text("a,b\n1,2\n")

    monkeypatch.setattr(bt.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0})())
    bt._run_stage("s8", [])

    history_dirs = list((rank_all / "history").iterdir())
    assert len(history_dirs) == 1
    assert (history_dirs[0] / "rank_by_pips_avg.csv").read_text() == "a,b\n1,2\n"


# Guarantee: bt _run_stage does not copy when s8 fails.
def test_run_stage_does_not_archive_on_s8_failure(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    rank_all = tmp_path / "rank" / "all"
    rank_all.mkdir(parents=True)
    (rank_all / "rank_by_pips_avg.csv").write_text("a,b\n1,2\n")

    monkeypatch.setattr(bt.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 1})())
    bt._run_stage("s8", [])

    assert not (rank_all / "history").exists()


# Guarantee: bt _run_stage does not copy even if a stage other than s8 succeeds.
def test_run_stage_does_not_archive_for_non_s8_stages(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    rank_all = tmp_path / "rank" / "all"
    rank_all.mkdir(parents=True)
    (rank_all / "rank_by_pips_avg.csv").write_text("a,b\n1,2\n")

    monkeypatch.setattr(bt.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 0})())
    bt._run_stage("s7", [])

    assert not (rank_all / "history").exists()


# Guarantee: bt _result_entries orders the result directories as rank/all → rank/all/history/<timestamp> (newest first) → monthly/<YYYY-MM>.
def test_result_entries_lists_latest_history_then_monthly(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    rank_all = tmp_path / "rank" / "all"
    rank_all.mkdir(parents=True)
    (rank_all / "rank_by_pips_avg.csv").write_text("a\n1\n")
    (rank_all / "history" / "20260101_000000").mkdir(parents=True)
    (rank_all / "history" / "20260201_000000").mkdir(parents=True)
    (tmp_path / "monthly" / "2026-06").mkdir(parents=True)

    entries = bt._result_entries()
    labels = [label for label, _ in entries]
    assert labels == [
        "rank/all (latest)",
        "rank/all/history/20260201_000000",
        "rank/all/history/20260101_000000",
        "monthly/2026-06",
    ]


# Guarantee: bt _view_results prints no results found if there is not a single result.
def test_view_results_no_results_prints_message(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    bt._view_results()
    assert "no results found" in capsys.readouterr().out


# Guarantee: bt _view_results displays the contents of the CSVs in the selected directory.
def test_view_results_selects_and_prints_csv(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    rank_all = tmp_path / "rank" / "all"
    rank_all.mkdir(parents=True)
    (rank_all / "rank_by_pips_avg.csv").write_text("a,b\n1,2\n")

    monkeypatch.setattr(bt, "_fzf_select", lambda choices, prompt: choices[0])
    bt._view_results()

    out = capsys.readouterr().out
    assert "a" in out and "b" in out and "1" in out and "2" in out


# Guarantee: bt flow, when a stage in the phase returns a non-zero exit code, aborts the phase, prints Phase failed to stderr and returns to the menu.
def test_flow_aborts_phase_on_stage_failure_and_returns_to_menu(monkeypatch, capsys):
    calls = []

    def fake_run_stage(name, extra):
        calls.append(name)
        return 1 if name == "s3" else 0

    monkeypatch.setattr(bt, "_run_stage", fake_run_stage)
    responses = iter(["2", "y", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))
    rc = bt.main(["flow"])
    assert rc == 0
    assert calls == ["s2", "s3"]
    assert "Phase failed" in capsys.readouterr().err


# Guarantee: bt <stage> [options] launches [sys.executable, core/<script>, *extra_args] with subprocess.run and passes the extra arguments as they are.
def test_stage_dispatch_forwards_extra_args_to_subprocess(monkeypatch):
    """When running a single stage, `bt <stage> <options>` actually passes the extra arguments to subprocess
    (_run_stage itself is not mocked; the real path that starts subprocess is used)."""
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return type("R", (), {"returncode": 0})()

    monkeypatch.setattr(bt.subprocess, "run", fake_run)
    rc = bt.main(["s5", "--tp-pips", "40", "--sl-pips", "15"])
    assert rc == 0
    assert calls == [
        [sys.executable, str(bt.CORE / "s5_position_engine.py"), "--tp-pips", "40", "--sl-pips", "15"]
    ]


# Guarantee: bt <stage> [options] launches [sys.executable, core/<script>, *extra_args] with subprocess.run and passes the extra arguments as they are.
def test_stage_dispatch_with_no_extra_args(monkeypatch):
    calls = []
    monkeypatch.setattr(bt.subprocess, "run", lambda cmd, **k: calls.append(cmd) or type("R", (), {"returncode": 0})())
    rc = bt.main(["s2"])
    assert rc == 0
    assert calls == [[sys.executable, str(bt.CORE / "s2_gen_strategies.py")]]


# Guarantee: bt _last_run_text returns never run if the target directory does not exist.
def test_last_run_text_never_run_for_missing_dir(tmp_path):
    assert bt._last_run_text(tmp_path / "nonexistent") == "never run"


# Guarantee: bt _last_run_text returns never run if the target directory has not a single file.
def test_last_run_text_never_run_for_empty_dir(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    assert bt._last_run_text(d) == "never run"


# Guarantee: bt _last_run_text returns updated today if less than 1 day has passed since the last update.
def test_last_run_text_updated_today(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    (d / "f.csv").write_text("x")
    assert bt._last_run_text(d) == "updated today"


# Guarantee: bt _last_run_text returns updated 1 day ago if 1 day or more and less than 2 days have passed since the last update.
def test_last_run_text_updated_one_day_ago(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    f = d / "f.csv"
    f.write_text("x")
    old = time.time() - 1.5 * 86400
    os.utime(f, (old, old))
    assert bt._last_run_text(d) == "updated 1 day ago"


# Guarantee: bt _last_run_text returns updated N days ago if 2 days or more have passed since the last update.
def test_last_run_text_updated_n_days_ago(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    f = d / "f.csv"
    f.write_text("x")
    old = time.time() - 3 * 86400
    os.utime(f, (old, old))
    assert bt._last_run_text(d) == "updated 3 days ago"


# Guarantee: bt _last_run_text takes the newest mtime as the last update if there are multiple files.
def test_last_run_text_uses_latest_file_among_many(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    old_f = d / "old.csv"
    old_f.write_text("x")
    old = time.time() - 5 * 86400
    os.utime(old_f, (old, old))
    (d / "new.csv").write_text("y")
    assert bt._last_run_text(d) == "updated today"


# Guarantee: bt _fzf_select prints fzf not found to stderr and returns None if fzf is not on PATH.
def test_fzf_select_not_found_in_path(monkeypatch, capsys):
    monkeypatch.setattr(bt.shutil, "which", lambda name: None)
    result = bt._fzf_select(["a", "b"], "prompt")
    assert result is None
    assert "fzf not found" in capsys.readouterr().err


# Guarantee: bt _fzf_select calls subprocess.run(["fzf", f"--prompt={prompt}> "], input="\n".join(choices), capture_output=True, text=True).
# Guarantee: bt _fzf_select returns the string if fzf returns a non-empty line with exit code 0.
def test_fzf_select_invokes_real_subprocess_with_expected_args(monkeypatch):
    """_fzf_select itself is not mocked; verifies the arguments actually passed to subprocess.run
    (--prompt, input, capture_output, text)."""
    monkeypatch.setattr(bt.shutil, "which", lambda name: "/usr/bin/fzf")
    captured = {}

    def fake_run(cmd, input=None, capture_output=None, text=None):
        captured.update(cmd=cmd, input=input, capture_output=capture_output, text=text)
        return type("R", (), {"stdout": "chosen\n", "returncode": 0})()

    monkeypatch.setattr(bt.subprocess, "run", fake_run)
    result = bt._fzf_select(["chosen", "other"], "result")

    assert result == "chosen"
    assert captured == {
        "cmd": ["fzf", "--prompt=result> "],
        "input": "chosen\nother",
        "capture_output": True,
        "text": True,
    }


# Guarantee: bt _fzf_select returns None when fzf returns a non-zero exit code.
def test_fzf_select_returns_none_on_nonzero_exit(monkeypatch):
    monkeypatch.setattr(bt.shutil, "which", lambda name: "/usr/bin/fzf")
    monkeypatch.setattr(bt.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": "x\n", "returncode": 1})())
    assert bt._fzf_select(["x"], "p") is None


# Guarantee: bt _fzf_select returns None if the output of fzf is empty.
def test_fzf_select_returns_none_on_empty_choice(monkeypatch):
    monkeypatch.setattr(bt.shutil, "which", lambda name: "/usr/bin/fzf")
    monkeypatch.setattr(bt.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": "\n", "returncode": 0})())
    assert bt._fzf_select(["x"], "p") is None


# Guarantee: bt _result_entries orders monthly/<YYYY-MM> newest first.
def test_result_entries_lists_monthly_newest_first(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIP_SIM_DATA", str(tmp_path))
    for ym in ["2026-04", "2026-06", "2026-05"]:
        (tmp_path / "monthly" / ym).mkdir(parents=True)
    labels = [label for label, _ in bt._result_entries()]
    assert labels == ["monthly/2026-06", "monthly/2026-05", "monthly/2026-04"]


# Guarantee: N in updated N days ago of bt _last_run_text is the number of elapsed days rounded down.
def test_last_run_text_n_days_is_floor(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    f = d / "f.csv"
    f.write_text("x")
    for days, expected in [(2.9, 2), (3.99, 3), (10.5, 10)]:
        old = time.time() - days * 86400
        os.utime(f, (old, old))
        assert bt._last_run_text(d) == f"updated {expected} days ago"
