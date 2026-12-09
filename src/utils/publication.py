"""Serialize publication and let readers reject an interrupted batch of results."""

import fcntl
import hashlib
import json
import os
import re
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

PENDING = Path("result/.promotion-pending")


def write_json(path: Path, record: dict) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    os.replace(part, path)


@contextmanager
def _lock(root: Path, mode: int) -> Iterator[None]:
    # The host TeX build and the container see the same bind-mounted directory.
    fd = os.open(root, os.O_DIRECTORY)
    try:
        fcntl.flock(fd, mode)
        yield
    finally:
        os.close(fd)


@contextmanager
def read_results(root: Path) -> Iterator[None]:
    """Hold a consistent view for the entire read (including all input tables)."""
    with _lock(root, fcntl.LOCK_SH):
        if os.path.lexists(root / PENDING):
            raise RuntimeError("Interrupted promotion: run 'uv run python -m src.utils.publication' in the container to recover.")
        yield


def _temporary(dest: Path, transaction: str, suffix: str) -> Path:
    return dest.with_name(f".{dest.name}.{transaction}.{suffix}")


def _project_file(root: Path, name: str) -> Path:
    path = Path(name)
    dest = root / path
    if path.is_absolute() or ".." in path.parts or dest == root or dest.resolve() != dest:
        raise ValueError(f"Expected a project file without symbolic links: {name!r}")
    if (path.parts[0].startswith(".") or path.parts[:2] in (("data", "raw"), ("data", "external"))
            or path in (PENDING, PENDING.with_name(PENDING.name + ".part"))):
        raise ValueError(f"Reserved publication path: {name!r}")
    return dest


def _record_path(root: Path, name: str) -> Path:
    record = _project_file(root, name)
    if record.parts[-2:] != ("out", "params_used.json"):
        raise ValueError(f"Invalid full-run record for publication: {record}")
    return record


def _destination(root: Path, name: str, record: Path) -> Path:
    path = _project_file(root, name)
    if path.is_relative_to(record.parent):
        raise ValueError(f"Publish outside the experiment's own output: {name}")
    return path


def _recover(root: Path) -> None:
    marker = root / PENDING
    if marker.resolve() != marker:
        raise ValueError(f"Expected a regular promotion journal: {marker}")
    if not marker.exists():
        return
    raw = marker.read_bytes()
    journal = json.loads(raw)
    transaction = journal["transaction"]
    if not re.fullmatch("[a-f0-9]{32}", transaction):
        raise ValueError("Invalid transaction in promotion journal")
    record_path = _record_path(root, journal["record"])
    record = json.loads(record_path.read_text(encoding="utf-8"))
    if record.get("publication_id") != hashlib.sha256(raw).hexdigest():
        raise ValueError(f"Promotion journal does not match the run record at {record_path}")
    committed = record["status"] == "completed"
    # Validate every destination before restoring any file.
    destinations = [(_destination(root, name, record_path), present) for name, present in journal["destinations"]]
    for dest, previously_present in destinations:
        backup = _temporary(dest, transaction, "previous")
        if committed:
            backup.unlink(missing_ok=True)
        elif backup.is_symlink() or backup.exists():
            os.replace(backup, dest)
        elif not previously_present:
            dest.unlink(missing_ok=True)
        _temporary(dest, transaction, "part").unlink(missing_ok=True)
    marker.unlink()


@contextmanager
def write_results(root: Path) -> Iterator[None]:
    """Recover a stopped writer before starting a run or publishing its outputs."""
    with _lock(root, fcntl.LOCK_EX):
        _recover(root)
        yield


@contextmanager
def publish(root: Path, staged: list[tuple[Path, Path]], record_path: Path) -> Iterator[str]:
    """Under write_results(), replace outputs and commit by recording the returned ID.

    The running record already exists. Its atomic replacement with a completed
    record is the commit point, including if the process dies before cleanup.
    """
    transaction = uuid4().hex
    marker = root / PENDING
    marker.parent.mkdir(parents=True, exist_ok=True)
    record_name = os.path.relpath(record_path, root)
    _record_path(root, record_name)
    destinations = [(os.path.relpath(dest, root), dest.is_symlink() or dest.exists()) for _, dest in staged]
    for name, _ in destinations:
        _destination(root, name, record_path)
    journal = {"transaction": transaction, "record": record_name, "destinations": destinations}
    raw = json.dumps(journal).encode()
    # Bind the journal to the experiment that prepared it. An edited path can
    # never redirect recovery, even to another file inside the project.
    publication_id = hashlib.sha256(raw).hexdigest()
    running = json.loads(record_path.read_text(encoding="utf-8"))
    write_json(record_path, dict(running, publication_id=publication_id))
    temporary_marker = marker.with_name(marker.name + ".part")
    temporary_marker.write_bytes(raw)
    os.replace(temporary_marker, marker)
    try:
        for source, dest in staged:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_dir():
                raise IsADirectoryError(dest)
            shutil.copyfile(source, _temporary(dest, transaction, "part"))
        for _, dest in staged:
            if dest.is_symlink() or dest.exists():
                os.replace(dest, _temporary(dest, transaction, "previous"))
            os.replace(_temporary(dest, transaction, "part"), dest)
        yield publication_id
    finally:
        _recover(root)


if __name__ == "__main__":
    import config

    with write_results(config.PROJECT_ROOT):
        print("Published results are ready.")
