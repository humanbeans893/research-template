"""Index the Claude Code and Codex sessions that worked in this repository.

Both agents keep their own transcripts (Claude Code under ~/.claude*/projects, Codex under
~/.codex/sessions). This writes one line per session to <ledger>/sessions.jsonl so that
either agent can find the other's history: engine, id, title, working directory, first and last
timestamp, the first user request, and the transcript path. Transcripts are referenced, not
copied; read_session.py prints one. Standard library only; read-only on both stores.

A session belongs to the repository when its working directory equals a path prefix or is
under that directory (matched on path-component boundaries). The prefixes include
the repository root, its git worktrees (read from .git/worktrees), every line of the optional
local file <ledger>/prefixes.txt, and every --prefix. In prefixes.txt and --prefix, a trailing
'*' selects a raw string prefix instead, e.g. /tmp/ks-* includes /tmp/ks-a. When the repository
moves, add its former path to prefixes.txt: older sessions stay recorded under that path.

Codex compresses a rollout to .jsonl.zst about a week after its last use. Reading those takes
Python 3.14 or the zstd command; without either, they are counted and skipped.

A rebuild does not drop sessions silently. A row of the previous index that this run did not find
again is kept: its transcript path follows a file that was compressed or archived, and
"transcript_missing" marks one that is gone. To start over, delete sessions.jsonl first.

usage: python3 index_sessions.py [--ledger DIR] [--repo DIR] [--claude-root DIR ...]
                                 [--codex-root DIR] [--prefix PATH ...] [--out FILE]
In a repository that forbids host Python, run it through run.sh (see the ledger README).
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    from compression import zstd
except ImportError:  # before Python 3.14
    zstd = None

CAN_DECOMPRESS = zstd is not None or shutil.which("zstd") is not None
HOME = Path.home()
STORES = ("projects", "sessions", "archived_sessions")
# What the applications, not the user, put into user messages.
INSERTED = ("<local-command", "<task-notification", "<environment_context", "<user_instructions", "<turn_aborted",
            "<codex_internal_context", "<recommended_plugins", "<external_codex_apps",
            "# AGENTS.md instructions", "Caveat: The messages below", "[Request interrupted",
            "This session is being continued from a previous conversation")
_HERE = Path(__file__).resolve()
# <ledger>/shared/tools/<tool>.py; fall back to ./.agent-runs when the tool is run from elsewhere.
DEFAULT_LEDGER = _HERE.parents[2] if len(_HERE.parents) > 2 else Path.cwd() / ".agent-runs"


@contextlib.contextmanager
def open_transcript(path: Path):
    """The transcript as lines of text, decompressed when Codex has compressed it."""
    if path.suffix != ".zst":
        with path.open(encoding="utf-8", errors="replace") as handle:
            yield handle
    elif not CAN_DECOMPRESS:
        raise OSError("reading a compressed transcript takes Python 3.14 or the zstd command")
    elif zstd is not None:
        with zstd.open(path, "rt", encoding="utf-8", errors="replace") as handle:
            yield handle
    else:
        with subprocess.Popen(["zstd", "-dcq", "--", str(path)], stdout=subprocess.PIPE) as process:
            yield io.TextIOWrapper(process.stdout, encoding="utf-8", errors="replace")
            if process.wait():  # reached only when the reader took every line
                raise OSError(f"zstd stopped with exit code {process.returncode}")


def transcript_rows(path: Path):
    with open_transcript(path) as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                yield row


def typed(part: str) -> str:
    """What the user typed in this part of a message."""
    if part.startswith("<command-"):  # a slash command counts when the user added words to it
        name, words = (re.search(rf"<command-{tag}>(.*?)</command-{tag}>", part, re.DOTALL) for tag in ("name", "args"))
        return f"{name[1]} {words[1]}" if name and words and words[1].strip() else ""
    return "" if part.startswith(INSERTED) else part


def message_of(row: dict) -> tuple[str, str] | None:
    """(speaker, text) when the user or the agent wrote something in this row."""
    if row.get("type") == "response_item":  # Codex
        message = row.get("payload")
    elif row.get("type") in ("user", "assistant") and not (row.get("isMeta") or row.get("isSidechain")):
        message = row.get("message")
    else:
        return None
    if not isinstance(message, dict) or message.get("role") not in ("user", "assistant"):
        return None
    content = message.get("content")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    parts = [part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str)
             and part.get("type") in ("text", "input_text", "output_text")] if isinstance(content, list) else []
    parts = [re.sub(r"<system-reminder>.*?</system-reminder>", "", part, flags=re.DOTALL).strip() for part in parts]
    if message["role"] == "user":
        parts = [typed(part) for part in parts]
    text = "\n".join(part for part in parts if part)
    return (message["role"], text) if text else None


def user_text(row: dict) -> str | None:
    speaker, text = message_of(row) or (None, None)
    return text if speaker == "user" else None


def repository_prefixes(repo: Path) -> list[str]:
    """The repository root and the paths of its git worktrees."""
    prefixes = [str(repo)]
    worktrees = repo / ".git" / "worktrees"
    if worktrees.is_dir():
        for gitdir in sorted(worktrees.glob("*/gitdir")):
            target = Path(gitdir.read_text(encoding="utf-8").strip())
            prefixes.append(str(target.parent))
    return prefixes


def claude_session(path: Path, relevant) -> dict | None:
    """The index row of one Claude Code transcript, or None when it worked elsewhere."""
    cwd = start = end = request = given_title = made_title = None
    for row in transcript_rows(path):
        cwd = cwd or row.get("cwd")
        if cwd and not relevant(cwd):
            return None
        given_title = row.get("customTitle") or given_title
        made_title = row.get("aiTitle") or made_title
        start = start or row.get("timestamp")
        end = row.get("timestamp") or end
        request = request or user_text(row)
    if not cwd:
        return None
    workflows = sorted(p.name for p in (path.with_suffix("") / "subagents" / "workflows").glob("wf_*"))
    return {"engine": "claude-code", "id": path.stem, "title": given_title or made_title, "cwd": cwd,
            "start": start, "end": end, "first_request": (request or "")[:300],
            "transcript": str(path), "workflows": workflows}


def codex_transcripts(root: Path) -> list[Path]:
    """Every rollout once: a plain file takes the place of its compressed copy."""
    found = {}
    for suffix in (".jsonl.zst", ".jsonl"):
        for path in [*root.glob(f"*/*/*/rollout-*{suffix}"),
                     *(root.parent / "archived_sessions").glob(f"rollout-*{suffix}")]:
            found[path.name.removesuffix(".zst")] = path
    return [found[name] for name in sorted(found)]


def codex_titles(root: Path) -> dict[str, str]:
    index = root.parent / "session_index.jsonl"
    return {row.get("id"): row.get("thread_name") for row in transcript_rows(index)} if index.is_file() else {}


def source_name(source) -> str | None:
    """vscode, exec, ... or what a subagent was for: guardian (automatic approval), review, thread_spawn."""
    if not isinstance(source, dict):
        return source
    kind = source.get("subagent", source)
    return kind if isinstance(kind, str) else kind.get("other") or next(iter(kind), None)


def codex_session(path: Path, relevant) -> dict | None:
    """The index row of one Codex rollout, or None when it worked elsewhere."""
    meta = end = request = None
    for row in transcript_rows(path):
        if meta is None and row.get("type") == "session_meta":
            meta = row["payload"]
            if not relevant(meta.get("cwd")):
                return None
        end = row.get("timestamp") or end
        request = request or user_text(row)
    if meta is None:
        return None
    return {"engine": "codex", "id": meta["id"], "title": None, "cwd": meta["cwd"],
            "start": meta.get("timestamp"), "end": end, "source": source_name(meta.get("source")),
            "first_request": (request or "")[:300], "transcript": str(path)}


def session_name(row: dict) -> str:
    return Path(row["transcript"]).name.removesuffix(".zst")


def locate(transcript: str) -> Path | None:
    """Where the transcript is now: Codex compresses, restores and archives its files."""
    path = Path(transcript.removesuffix(".zst"))
    places = [path]
    store = next((p for p in path.parents if p.name in ("sessions", "archived_sessions")), None)
    if store and path.name.startswith("rollout-"):
        day = path.name.removeprefix("rollout-")[:10].replace("-", "/")
        places += [store.parent / "sessions" / day / path.name, store.parent / "archived_sessions" / path.name]
    for place in places:
        for candidate in (place, place.with_name(place.name + ".zst")):
            if candidate.is_file():
                return candidate
    return None


def kept_rows(previous: Path, rows: list[dict]) -> list[dict]:
    """Rows of the previous index that this run did not find again."""
    found = {session_name(row) for row in rows}
    kept = []
    for row in transcript_rows(previous) if previous.is_file() else ():
        if session_name(row) in found:
            continue
        row.setdefault("title", None)  # an index from before titles has none
        row.pop("transcript_missing", None)
        path = locate(row["transcript"])
        if path:
            row["transcript"] = str(path)
        # A store that this run cannot see, such as one not mounted in the container, says nothing.
        elif any(p.name in STORES and p.is_dir() for p in Path(row["transcript"]).parents):
            row["transcript_missing"] = True
        kept.append(row)
    return kept


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    parser.add_argument("--repo", type=Path,
                        help="repository root as the sessions saw it (default: the ledger's parent)")
    parser.add_argument("--claude-root", type=Path, action="append",
                        help="Claude Code store (repeatable; default: every ~/.claude*/projects)")
    parser.add_argument("--codex-root", type=Path, default=HOME / ".codex" / "sessions")
    parser.add_argument("--prefix", action="append", default=[],
                        help="extra directory prefix; trailing '*' means a raw string prefix (repeatable)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    repo = args.repo or args.ledger.resolve().parent
    prefixes = repository_prefixes(repo) + list(args.prefix)
    extra = args.ledger / "prefixes.txt"
    if extra.exists():
        prefixes += [line.strip() for line in extra.read_text(encoding="utf-8").splitlines()
                     if line.strip() and not line.startswith("#")]
    prefixes = tuple(dict.fromkeys(prefixes))
    raw_prefixes = tuple(p[:-1] for p in prefixes if p.endswith("*"))
    path_prefixes = tuple(p.rstrip("/") for p in prefixes if not p.endswith("*"))

    def relevant(cwd):
        return bool(cwd) and (cwd.startswith(raw_prefixes)
                              or any(cwd == p or cwd.startswith(p + "/") for p in path_prefixes))

    out = args.out or args.ledger / "sessions.jsonl"
    # One rebuild of an index at a time, or a scan from before another agent's rebuild would put
    # older rows back over newer ones. The lock on the directory is released at exit.
    fcntl.flock(os.open(out.parent, os.O_RDONLY), fcntl.LOCK_EX)
    unreadable = []

    def index_row(job):
        read, path = job
        try:
            return read(path, relevant)
        except Exception as error:  # one odd transcript must not stop the others; it is reported below
            unreadable.append(f"{path}: {error!r}")
            return None

    claude_roots = args.claude_root or sorted(HOME.glob(".claude*/projects"))
    rollouts = codex_transcripts(args.codex_root)
    readable = [path for path in rollouts if CAN_DECOMPRESS or path.suffix != ".zst"]
    jobs = [(claude_session, path) for root in claude_roots for path in sorted(root.glob("*/*.jsonl"))]
    jobs += [(codex_session, path) for path in readable]
    with ThreadPoolExecutor(8) as pool:
        rows = [row for row in pool.map(index_row, jobs) if row]
    # Of copies of one session, the one with the latest entry counts.
    rows = list({session_name(row): row for row in sorted(rows, key=lambda row: row["end"] or "")}.values())

    kept = kept_rows(out, rows)
    rows = sorted([*rows, *kept], key=lambda row: row.get("start") or "")
    titles = codex_titles(args.codex_root)
    for row in rows:
        row["title"] = titles.get(row["id"]) or row.get("title")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=out.parent, prefix=out.name, delete=False) as draft:
        draft.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    Path(draft.name).replace(out)

    counts = {}
    for row in rows:
        counts[row["engine"]] = counts.get(row["engine"], 0) + 1
    print(f"{out}: {len(rows)} sessions {counts}; prefixes {list(prefixes)}")
    missing = sum("transcript_missing" in row for row in kept)
    print(f"{len(kept)} kept from the previous index, {missing} of them with a missing transcript; "
          f"{len(rollouts) - len(readable)} compressed transcripts skipped (they need Python 3.14 or zstd)")
    if unreadable:
        print("unreadable:", *unreadable, sep="\n  ")


if __name__ == "__main__":
    main()
