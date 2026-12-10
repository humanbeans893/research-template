"""Checks scripts/new_experiment.py (make experiment SLUG=<slug>)."""

import datetime
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from scripts import new_experiment

ROOT = Path(__file__).resolve().parents[1]
TODAY = datetime.date(2026, 1, 2)
# A header-only index, so the test does not depend on this project's experiments.
EMPTY_INDEX = "# 実験インデックス\n\n| # | slug | 一行で | 状態 |\n|---|---|---|---|\n"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "experiments" / "_template", tmp_path / "experiments" / "_template",
                    ignore=shutil.ignore_patterns("__pycache__", "smoke"))
    (tmp_path / "experiments" / "EXP_SUMMARY.md").write_text(EMPTY_INDEX, encoding="utf-8")
    return tmp_path


def test_creates_numbered_filled_experiments_and_index_rows(root: Path) -> None:
    ready = Barrier(2)

    def create(slug: str) -> Path:
        ready.wait(timeout=5)
        return new_experiment.create(root, slug, TODAY)

    with ThreadPoolExecutor(max_workers=2) as pool:
        paths = sorted(pool.map(create, ("a", "b_c")))
    assert [path.name[:3] for path in paths] == ["001", "002"]
    assert {path.name[4:] for path in paths} == {"a", "b_c"}
    for path in paths:
        assert (path / "out" / ".gitkeep").is_file()
        for name in new_experiment.FILLED:
            text = (path / name).read_text(encoding="utf-8")
            assert "NNN_<slug>" not in text and "YYYY-MM-DD" not in text, f"{path.name}/{name}"
    rows = [line for line in (root / "experiments" / "EXP_SUMMARY.md").read_text(encoding="utf-8").splitlines()
            if line.startswith("| 0")]
    assert rows == [f"| {path.name[:3]} | {path.name[4:]} | (実行前) | 進行中 |" for path in paths]


def test_retries_prepared_creation_after_index_replacement(root: Path) -> None:
    created = new_experiment.create(root, "pending", TODAY)
    created.rename(created.with_name(f".creating-{created.name}"))
    assert new_experiment.create(root, "pending", TODAY) == created
    assert (created / "run.py").is_file()
    index = (root / "experiments" / "EXP_SUMMARY.md").read_text()
    assert index.count("| 001 | pending |") == 1


def test_numbers_continue_after_the_highest_directory_or_index_row(root: Path) -> None:
    (root / "experiments" / "007_old").mkdir()
    assert new_experiment.create(root, "next", TODAY).name == "008_next"


@pytest.mark.parametrize("slug", ["Bad-Slug", "", "a" * 41, "trailing_"])
def test_invalid_slugs_stop(root: Path, slug: str) -> None:
    with pytest.raises(AssertionError):
        new_experiment.create(root, slug, TODAY)


def test_a_reused_slug_stops(root: Path) -> None:
    new_experiment.create(root, "a", TODAY)
    with pytest.raises(AssertionError, match="already used"):
        new_experiment.create(root, "a", TODAY)
