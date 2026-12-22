"""Print an earlier conversation of this repository, so that the old session need not be reopened.

usage: python3 read_session.py WORD... [--last N] [--chars N]   print the matching session, or list several
       python3 read_session.py --search WORD...                 list the sessions that talked about WORD...

WORDs match a session id, or the title and the first 300 characters of the first request in
<ledger>/sessions.jsonl (build it with index_sessions.py). Only what the user and the agent wrote
is printed, without tool calls and their output. Codex's automatic approval reviews (source
"guardian") are found by id only. Standard library only; read-only. In a repository that forbids
host Python, run it through run.sh.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from index_sessions import DEFAULT_LEDGER, locate, message_of, transcript_rows


def conversation(row: dict) -> tuple[Path, list[tuple[str, str, str]]]:
    """The transcript's path and the (time, speaker, text) of every message in it."""
    path = locate(row["transcript"])
    if path is None:
        raise OSError(f"no file {row['transcript']}: it was deleted, or its store is not visible from here")
    talk = [(entry.get("timestamp") or "", message_of(entry)) for entry in transcript_rows(path)]
    return path, [(when[:16].replace("T", " "), *message) for when, message in talk if message]


def holds(text: str, words: list[str]) -> bool:
    return all(word.lower() in text.lower() for word in words)


def select(rows: list[dict], words: list[str]) -> list[dict]:
    if len(words) == 1 and len(words[0]) >= 8:
        by_id = [row for row in rows if row["id"].startswith(words[0])]
        if by_id:
            return by_id
    return [row for row in rows if row.get("source") != "guardian"
            and holds(f"{row.get('title') or ''}\n{row['first_request']}", words)]


def describe(row: dict) -> str:
    title = row.get("title") or row["first_request"][:60].replace("\n", " ") or "(no title)"
    engine = f"{row['engine']}/{row['source']}" if row.get("source") else row["engine"]
    return f"{(row.get('start') or '')[:10]}  {engine}  {row['id']}  {title}"


def search(rows: list[dict], words: list[str]) -> None:
    found = 0
    searched = [row for row in rows if row.get("source") != "guardian"]
    for row in searched:
        try:
            hits = [text for _, _, text in conversation(row)[1] if holds(text, words)]
        except Exception as error:  # one odd transcript must not stop the search
            print(f"{describe(row)}\n    unreadable: {error}")
            continue
        if hits:
            found += 1
            at = hits[-1].lower().find(words[0].lower())
            print(f"{describe(row)}  ({len(hits)} messages)\n    ..."
                  + hits[-1][max(at - 80, 0):at + 160].replace("\n", " ") + "...")
    print(f"{found} of {len(searched)} sessions; {len(rows) - len(searched)} automatic approval reviews not searched")


def show(row: dict, repo: Path, last: int, chars: int) -> None:
    try:
        path, talk = conversation(row)
    except Exception as error:
        raise SystemExit(f"{describe(row)}\nunreadable: {error}") from error
    shown = talk[-last:] if last else talk
    print(f"{describe(row)}\n{path}\n{len(shown)} of {len(talk)} messages, times in UTC "
          "(--last 0 for all messages, --chars 0 for whole ones)")
    if not Path(row["cwd"]).is_relative_to(repo):
        print(f"This session worked in {row['cwd']}; the repository is now {repo}. "
              "Use the current path: writing to a former one creates that folder again.")
    for when, speaker, text in shown:
        cut = f" ... [{len(text) - chars} more characters]" if chars and len(text) > chars else ""
        print(f"\n[{when}] {speaker}: {text[:chars] if chars else text}{cut}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("words", nargs="+", metavar="WORD", help="session id, or words of the title or first request")
    parser.add_argument("--search", action="store_true", help="look for the words inside the conversations")
    parser.add_argument("--last", type=int, default=20, help="messages to print, 0 for all (default: 20)")
    parser.add_argument("--chars", type=int, default=1000, help="characters per message, 0 for all (default: 1000)")
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    args = parser.parse_args()
    index = args.ledger / "sessions.jsonl"
    if not index.is_file():
        raise SystemExit(f"There is no {index} yet: run index_sessions.py first.")
    rows = list(transcript_rows(index))
    if args.search:
        search(rows, args.words)
        return
    chosen = select(rows, args.words)
    if len(chosen) == 1:
        show(chosen[0], args.ledger.resolve().parent, args.last, args.chars)
    elif chosen:
        print(*map(describe, chosen), f"{len(chosen)} sessions: choose one by its id", sep="\n")
    else:
        raise SystemExit("No title or first request holds these words. Try --search to look inside the conversations.")


if __name__ == "__main__":
    main()
