"""Checks the run harness (src/utils/experiment.py) and the experiment template.

A run records what produced it, --smoke never touches the full run or result/,
a completed run is not overwritten by accident, and promotion needs committed code.
"""

import fcntl
import json
import multiprocessing
import os
import shutil
import signal
import subprocess
import sys
import threading
import types
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from src.utils import experiment, publication

ROOT = Path(__file__).resolve().parents[1]
PARAMS = types.SimpleNamespace(SEED=1, PARAMS={"n": 100}, SMOKE={"n": 2})


@pytest.fixture
def run_file(tmp_path, monkeypatch) -> str:
    monkeypatch.setattr(experiment, "git_state", lambda paths: {"commit": "abc", "dirty": []})
    monkeypatch.setattr(experiment.config, "PROJECT_ROOT", tmp_path)
    (tmp_path / "001_toy").mkdir()
    return str(tmp_path / "001_toy" / "run.py")


def _record(run_file: str, *parts: str) -> dict:
    path = Path(run_file).parent.joinpath("out", *parts, experiment.RECORD)
    return json.loads(path.read_text(encoding="utf-8"))


def test_smoke_applies_its_values_never_promotes_and_leaves_the_full_run_alone(run_file) -> None:
    with experiment.start(run_file, PARAMS, ["--smoke"]) as run:
        assert run.params == {"n": 2}
        run.out("t.csv").write_text("a\n1\n", encoding="utf-8")
        with pytest.raises(AssertionError, match="--smoke"):
            run.promote("t.csv")
    record = _record(run_file, "smoke")
    assert (record["status"], record["smoke"], record["params"]) == ("completed", True, {"n": 2})
    assert not (Path(run_file).parent / "out" / experiment.RECORD).exists()
    with experiment.start(run_file, PARAMS, []) as run:
        with pytest.raises(ValueError, match="smoke"):
            run.promote("smoke/t.csv")
        with pytest.raises(ValueError, match="smoke"):
            run.out("smoke/t.csv")


def test_a_completed_full_run_is_not_overwritten_without_the_flag(run_file) -> None:
    params = types.SimpleNamespace(SEED=1, PARAMS={"model": {"seed": 12}})
    with experiment.start(run_file, params, []) as run:
        run.stage("only stage")
        assert run.params["model"].pop("seed") == 12
    record = _record(run_file)
    assert record["params"] == params.PARAMS == {"model": {"seed": 12}}
    assert (record["status"], record["seed"], record["git"]["commit"]) == ("completed", 1, "abc")
    assert [stage["title"] for stage in record["stages"]] == ["only stage"]
    with pytest.raises(AssertionError, match="--overwrite"):
        with experiment.start(run_file, PARAMS, []):
            pass
    with experiment.start(run_file, PARAMS, ["--overwrite"]):
        pass


def test_a_rerun_clears_what_the_earlier_run_left(run_file) -> None:
    out = Path(run_file).parent / "out"
    with experiment.start(run_file, PARAMS, []) as run:
        run.out("kept.csv").write_text("1\n", encoding="utf-8")
        run.out("figures/stale.png").write_text("x", encoding="utf-8")
    with experiment.start(run_file, PARAMS, ["--smoke"]) as run:
        run.out("smoke.csv").write_text("1\n", encoding="utf-8")
    with experiment.start(run_file, PARAMS, ["--overwrite"]) as run:
        assert not (out / "figures").exists() and not (out / "kept.csv").exists()
        assert (out / "smoke" / "smoke.csv").is_file(), "a full run leaves out/smoke/ alone"
        run.out("kept.csv").write_text("2\n", encoding="utf-8")
    assert sorted(p.name for p in out.iterdir()) == [experiment.LOCK, "kept.csv", experiment.RECORD, "smoke"]


def test_files_no_recorded_run_wrote_need_the_flag(run_file) -> None:
    out = Path(run_file).parent / "out"
    out.mkdir()
    (out / "manual.csv").write_text("1\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="no recorded run"):
        with experiment.start(run_file, PARAMS, []):
            pass
    assert (out / "manual.csv").is_file()


@pytest.mark.parametrize("name", ["../escape.csv", "/tmp/escape.csv", "."])
def test_outputs_cannot_leave_the_output_directory(run_file, name: str) -> None:
    with experiment.start(run_file, PARAMS, []) as run:
        with pytest.raises(AssertionError, match="not a file under"):
            run.out(name)
        with pytest.raises(AssertionError, match="not a file under"):
            run.promote(name)


def test_a_failed_run_is_recorded_and_can_be_rerun(run_file) -> None:
    with pytest.raises(RuntimeError, match="boom"):
        with experiment.start(run_file, PARAMS, []) as run:
            run.out("partial.csv").write_text("1\n", encoding="utf-8")
            raise RuntimeError("boom")
    record = _record(run_file)
    assert record["status"] == "failed" and "boom" in record["error"]
    with experiment.start(run_file, PARAMS, []):
        pass
    assert not (Path(run_file).parent / "out" / "partial.csv").exists(), "a retry clears the failed run's outputs"
    assert _record(run_file)["status"] == "completed"


def test_a_dead_run_recorded_as_running_is_cleared(run_file) -> None:
    # Its lock is free, so SIGKILL or out of memory ended it.
    out = Path(run_file).parent / "out"
    out.mkdir()
    (out / experiment.RECORD).write_text(json.dumps({"status": "running", "started": "earlier"}), encoding="utf-8")
    (out / "partial.csv").write_text("1\n", encoding="utf-8")
    with experiment.start(run_file, PARAMS, []):
        assert not (out / "partial.csv").exists()
    assert _record(run_file)["status"] == "completed"


def test_a_live_run_holds_its_output_directory(run_file) -> None:
    out = Path(run_file).parent / "out"
    out.mkdir()
    (out / "live.csv").write_text("1\n", encoding="utf-8")
    with open(out / experiment.LOCK, "w") as other_run:
        fcntl.flock(other_run, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(AssertionError, match="Another run"):
            with experiment.start(run_file, PARAMS, ["--overwrite"]):
                pass
    assert (out / "live.csv").is_file(), "the outputs of a live run are kept"


def test_promotion_happens_only_when_the_run_completes(run_file, tmp_path) -> None:
    tables = tmp_path / "tables"
    with pytest.raises(RuntimeError):
        with experiment.start(run_file, PARAMS, []) as run:
            run.out("t.csv").write_text("a\n1\n", encoding="utf-8")
            run.promote("t.csv", dest_dir=tables)
            raise RuntimeError("a later stage fails")
    assert not (tables / "t.csv").exists(), "a failed run must not reach result/"
    with experiment.start(run_file, PARAMS, []) as run:
        run.out("t.csv").write_text("a\n2\n", encoding="utf-8")
        promoted = run.promote("t.csv", dest_dir=tables)
        assert not promoted.exists(), "copied at completion, not at the call"
    assert promoted.read_text(encoding="utf-8") == "a\n2\n" and not list(tables.glob("*.part"))


def test_promotion_needs_committed_code(run_file, monkeypatch, tmp_path) -> None:
    with experiment.start(run_file, PARAMS, []) as run:
        run.out("t.csv").write_text("a\n1\n", encoding="utf-8")
        promoted = run.promote("t.csv", dest_dir=tmp_path / "tables")
    assert promoted.read_text(encoding="utf-8") == "a\n1\n"
    assert _record(run_file)["promoted"] == ["tables/t.csv"]
    monkeypatch.setattr(experiment, "git_state", lambda paths: {"commit": "abc", "dirty": [" M src/x.py"]})
    with experiment.start(run_file, PARAMS, ["--overwrite"]) as run:
        run.out("t.csv").write_text("a\n2\n", encoding="utf-8")
        with pytest.raises(AssertionError, match="Commit"):
            run.promote("t.csv", dest_dir=tmp_path / "tables")


def test_smoke_values_must_be_parameters(run_file) -> None:
    with pytest.raises(AssertionError, match="SMOKE"):
        with experiment.start(run_file, types.SimpleNamespace(SEED=1, PARAMS={"n": 1}, SMOKE={"m": 1}), ["--smoke"]):
            pass


def _project_copy(tmp_path: Path) -> Path:
    # Runs happen in a copy, so that nothing is written into the repository.
    project = tmp_path / "project"
    shutil.copytree(ROOT / "src", project / "src", ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("config.py", "uv.lock"):
        shutil.copy2(ROOT / name, project / name)
    return project


def test_a_run_stopped_by_sigterm_is_recorded_as_failed(tmp_path) -> None:
    project = _project_copy(tmp_path)
    target = project / "experiments" / "001_sleeper"
    target.mkdir(parents=True)
    (target / "run.py").write_text(
        "import sys, time, types\n"
        f"sys.path.insert(0, {str(project)!r})\n"
        "from src.utils import experiment\n"
        "params = types.SimpleNamespace(SEED=1, PARAMS={})\n"
        "with experiment.start(__file__, params, []):\n"
        "    print('ready', flush=True)\n"
        "    time.sleep(60)\n",
        encoding="utf-8",
    )
    process = subprocess.Popen([sys.executable, str(target / "run.py")], cwd=project, stdout=subprocess.PIPE, text=True)
    for line in process.stdout:
        if line.strip() == "ready":
            break
    process.send_signal(signal.SIGTERM)
    assert process.wait(timeout=30) == 128 + signal.SIGTERM
    record = json.loads((target / "out" / experiment.RECORD).read_text(encoding="utf-8"))
    assert record["status"] == "failed" and "finished" in record


def test_the_template_runs_and_writes_only_to_its_out(tmp_path) -> None:
    project = _project_copy(tmp_path)
    target = project / "experiments" / "999_probe"
    shutil.copytree(ROOT / "experiments" / "_template", target, ignore=shutil.ignore_patterns("__pycache__", "smoke"))
    before = set(project.rglob("*"))
    result = subprocess.run([sys.executable, str(target / "run.py"), "--smoke"], cwd=project,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
    written = sorted(p for p in set(project.rglob("*")) - before if p.is_file())
    assert written and all(p.is_relative_to(target / "out" / "smoke") for p in written), written
    assert json.loads((target / "out" / "smoke" / experiment.RECORD).read_text(encoding="utf-8"))["status"] == "completed"


def test_promotion_is_refused_when_the_code_changed_during_the_run(run_file, monkeypatch, tmp_path) -> None:
    states = iter([{"commit": "abc", "dirty": []}, {"commit": "abc", "dirty": [" M src/x.py"]}])
    monkeypatch.setattr(experiment, "git_state", lambda paths: next(states))
    with pytest.raises(AssertionError, match="code changed during the run"):
        with experiment.start(run_file, PARAMS, []) as run:
            run.out("t.csv").write_text("a\n1\n", encoding="utf-8")
            run.promote("t.csv", dest_dir=tmp_path / "tables")
    assert not (tmp_path / "tables" / "t.csv").exists()
    assert _record(run_file)["status"] == "failed"


def test_promotion_checks_input_tables_in_git(tmp_path, monkeypatch) -> None:
    project = tmp_path
    monkeypatch.setattr(experiment.config, "PROJECT_ROOT", project)
    source = project / "result/tables/upstream.csv"
    source.parent.mkdir(parents=True)
    source.write_text("1\n")
    run_file = project / "experiments/001_toy/run.py"
    run_file.parent.mkdir(parents=True)
    run_file.touch()
    (project / ".gitignore").write_text("ignored.csv\n")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=Test", "-c", "user.email=test@example.org",
                                                "commit", "-qm", "input"]):
        subprocess.run(["git", *args], cwd=project, check=True)
    source.write_text("2\n")
    with pytest.raises(AssertionError, match="upstream.csv"):
        with experiment.start(str(run_file), PARAMS, []) as run:
            run.out("derived.csv").write_text(source.read_text())
            run.promote("derived.csv", dest_dir=source.parent)
    assert not (source.parent / "derived.csv").exists()
    explicit = types.SimpleNamespace(SEED=1, PARAMS={}, INPUT_TABLES=("upstream.csv",))
    source.write_text("1\n")
    ignored = source.parent / "ignored.csv"
    ignored.write_text("3\n")
    with pytest.raises(AssertionError, match="untracked input: result/tables/ignored.csv"):
        with experiment.start(str(run_file), PARAMS, []) as run:
            run.out("derived.csv").write_text(ignored.read_text())
            run.promote("derived.csv", dest_dir=source.parent)
    with experiment.start(str(run_file), explicit, []) as run:
        # An independent writer does not invalidate the declared table.
        ignored.write_text("4\n")
        run.out("derived.csv").write_text(source.read_text())
        run.promote("derived.csv", dest_dir=source.parent)
    assert _record(str(run_file))["input_tables"] == ["result/tables/upstream.csv"]
    explicit.INPUT_TABLES = ("ignored.csv",)
    with pytest.raises(AssertionError, match="untracked input"):
        with experiment.start(str(run_file), explicit, ["--overwrite"]) as run:
            run.out("another.csv").write_text(ignored.read_text())
            run.promote("another.csv", dest_dir=source.parent)
    explicit.INPUT_TABLES = ("missing.csv",)
    with pytest.raises(FileNotFoundError, match="missing.csv"), experiment.start(str(run_file), explicit, []):
        pytest.fail("A declared input was missing")


def test_promotion_is_all_or_none(run_file, monkeypatch, tmp_path) -> None:
    tables = tmp_path / "tables"
    tables.mkdir()
    for name in ("a.csv", "b.csv"):
        (tables / name).write_text("old\n", encoding="utf-8")
    real_replace = experiment.os.replace

    def failing_replace(source, dest):
        if Path(source).name.startswith(".b.csv.") and Path(source).name.endswith(".part"):
            raise OSError("disk full")
        return real_replace(source, dest)

    monkeypatch.setattr(experiment.os, "replace", failing_replace)
    with pytest.raises(OSError, match="disk full"):
        with experiment.start(run_file, PARAMS, []) as run:
            for name in ("a.csv", "b.csv"):
                run.out(name).write_text("new\n", encoding="utf-8")
                run.promote(name, dest_dir=tables)
    assert {p.name: p.read_text(encoding="utf-8") for p in tables.iterdir()} == {"a.csv": "old\n", "b.csv": "old\n"}


@pytest.mark.parametrize("after_commit", [False, True])
def test_interrupted_publication_recovers_the_entire_batch(run_file, tmp_path, after_commit) -> None:
    tables = tmp_path / "result/tables"
    tables.mkdir(parents=True)
    a, b = tables / "a.csv", tables / "b.csv"
    a.write_text("old")
    params = types.SimpleNamespace(SEED=1, PARAMS={}, INPUT_TABLES=())

    def interrupted_run():
        replace = os.replace

        def interrupt_at_commit(source, dest):
            replace(source, dest)
            if after_commit:
                stop = dest.name == experiment.RECORD and json.loads(dest.read_text())["status"] == "completed"
            else:
                stop = dest == a
            if stop:
                os.kill(os.getpid(), signal.SIGKILL)

        os.replace = interrupt_at_commit
        with experiment.start(run_file, params, []) as run:
            for dest in (a, b):
                run.out(dest.name).write_text("new")
                run.promote(dest.name, dest_dir=tables)

    writer = multiprocessing.get_context("fork").Process(target=interrupted_run)
    writer.start()
    writer.join(10)
    assert writer.exitcode == -signal.SIGKILL
    with pytest.raises(RuntimeError, match="Interrupted promotion"), publication.read_results(tmp_path):
        pytest.fail("A reader reached an unfinished batch")
    marker = tmp_path / publication.PENDING
    original = marker.read_bytes()
    journal = json.loads(original)
    journal["destinations"].append(["result/tables/unrelated.csv", False])
    marker.write_text(json.dumps(journal))
    with pytest.raises(ValueError, match="does not match"), publication.write_results(tmp_path):
        pytest.fail("An altered journal must not be used for recovery")
    marker.write_bytes(original)
    # Another experiment uses the same startup recovery as a retry.
    other = tmp_path / "002_other/run.py"
    with experiment.start(str(other), params, []):
        pass
    with publication.read_results(tmp_path):
        assert a.read_text() == ("new" if after_commit else "old")
        assert b.exists() == after_commit
        assert sorted(path.name for path in tables.iterdir()) == (["a.csv", "b.csv"] if after_commit else ["a.csv"])
    assert _record(run_file)["status"] == ("completed" if after_commit else "running")


def test_concurrent_publications_keep_each_result_set_together(run_file, tmp_path, monkeypatch) -> None:
    tables = tmp_path / "result/tables"
    params = types.SimpleNamespace(SEED=1, PARAMS={}, INPUT_TABLES=())
    both_ready = threading.Barrier(2, timeout=5)
    original_replace = os.replace

    def check_locked_replace(source, dest):
        if dest == tables / "a.csv":
            reader = os.open(tmp_path, os.O_DIRECTORY)
            try:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(reader, fcntl.LOCK_SH | fcntl.LOCK_NB)
            finally:
                os.close(reader)
        original_replace(source, dest)

    monkeypatch.setattr(os, "replace", check_locked_replace)

    def write_pair(script):
        with experiment.start(str(script), params, []) as run:
            for name in ("a.csv", "b.csv"):
                run.out(name).write_text(run.name)
                run.promote(name, dest_dir=tables)
            both_ready.wait()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(write_pair, [run_file, tmp_path / "002_other/run.py"]))
    with publication.read_results(tmp_path):
        assert (tables / "a.csv").read_text() == (tables / "b.csv").read_text()


def test_an_unreadable_record_needs_the_flag(run_file) -> None:
    out = Path(run_file).parent / "out"
    out.mkdir()
    (out / experiment.RECORD).write_text('{"status": "runn', encoding="utf-8")  # cut off by a kill
    with pytest.raises(AssertionError, match="unreadable"):
        with experiment.start(run_file, PARAMS, []):
            pass
    with experiment.start(run_file, PARAMS, ["--overwrite"]):
        pass
    assert _record(run_file)["status"] == "completed"
