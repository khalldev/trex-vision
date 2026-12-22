#!/usr/bin/env python3
"""trex-vision: fzf pickers for the Rex terminal.

Commands (BLOCK is a Rex pane id, ROOT a folder):
  changes BLOCK              pick from files the pane's Claude session changed
  find BLOCK                 live search of names and content in the pane's workspace
  root BLOCK                 print the folder `find` searches
  changes-rows BLOCK         print the rows `changes` shows, for debugging
  preview-change TARGET      fzf preview for a `changes` row
  search-rows ROOT QUERY     fzf rows for a `find` query

Runs on the Python 3.9 that ships with macOS and uses only the standard library.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple
from urllib.parse import unquote

os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get("PATH", "")

SELF = Path(__file__).resolve()
PYTHON = shlex.quote(sys.executable)
CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
PALETTE = ["36", "35", "33", "34", "32", "91"]
WORKSPACE_REPOS = range(2, 7)
MAX_NAME_MATCHES = 100
MAX_CONTENT_MATCHES = 2000
MAX_BROWSE_FILES = 5000
LINE_WIDTH = 200
ANDROID_STUDIO = Path("/Applications/Android Studio.app/Contents/MacOS/studio")
XCODE_SUFFIXES = {".swift", ".m", ".h"}
REQUIRED_TOOLS = ("rex", "git", "fzf", "rg", "bat", "delta")
# "ansi" draws previews with the terminal's own 16 colors, so they follow the Rex theme.
SYNTAX_THEME = os.environ.get("BAT_THEME") or "ansi"
KEYS_HELP = "enter: edit   ctrl-o: Xcode/Android Studio   ctrl-/: preview   esc: close"


def run(*args: str, cwd: Optional[Path] = None) -> str:
    """Runs a command and returns its stdout, or "" when it cannot run."""
    try:
        done = subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace")
    except (FileNotFoundError, NotADirectoryError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def paint(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m"


def color(name: str) -> str:
    """The same color for a project name in every picker."""
    return PALETTE[sum(map(ord, name)) % len(PALETTE)]


def short_dir(path: str) -> str:
    """Shortens a folder path, keeping the source set after `src` (main, test, debug)."""
    segs = path.split("/") if path else []
    keep = segs.index("src") + 2 if "src" in segs[:4] else 3
    return "/".join(segs[:keep] + ["…", segs[-1]]) if len(segs) > keep + 1 else path


def split_name(path: str) -> Tuple[str, str]:
    head, _, tail = path.rpartition("/")
    return tail, short_dir(head)


def plural(count: int, word: str, suffix: str = "s") -> str:
    return f"{count} {word}{'' if count == 1 else suffix}"


def fail(message: str) -> None:
    print(message)
    time.sleep(1.5)


# Claude session of a pane

def resume_id(command: List[str]) -> Optional[str]:
    if "--resume" not in command:
        return None
    i = command.index("--resume") + 1
    return command[i] if i < len(command) else None


def read_transcripts(session: str, projects: Path = CLAUDE_PROJECTS) -> Tuple[List[Path], Optional[str]]:
    """Edited paths in the session and its subagents, newest first, and the session's last cwd."""
    main = list(projects.glob(f"*/{session}.jsonl"))
    files = main + list(projects.glob(f"*/{session}/subagents/*.jsonl"))
    edits: List[Tuple[str, str]] = []
    last_cwd = None
    for file in files:
        for entry in _json_lines(file):
            if file in main and entry.get("cwd"):
                last_cwd = entry["cwd"]
            if entry.get("type") != "assistant":
                continue
            for block in (entry.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in EDIT_TOOLS:
                    inp = block.get("input") or {}
                    path = inp.get("file_path") or inp.get("notebook_path")
                    if path:
                        edits.append((entry.get("timestamp", ""), path))
    newest_first = [p for _, p in sorted(edits, key=lambda e: e[0], reverse=True)]
    return [Path(p) for p in dict.fromkeys(newest_first)], last_cwd


def _json_lines(file: Path) -> Iterable[dict]:
    try:
        with file.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    yield entry
    except OSError:
        return


def _rex_json(block: str, method: str) -> dict:
    try:
        return json.loads(run("rex", "block", "call", "-b", block, method) or "{}")
    except ValueError:
        return {}


@dataclass
class Session:
    cwd: Optional[Path]
    edits: List[Path]


def pane_session(block: str) -> Session:
    """Edits and folder of the Claude session in a pane, else the pane's own folder."""
    records = [r for r in _rex_json(block, "program_resume_records").get("records", [])
               if r.get("program") == "claude"]
    cwd, edits = None, []
    if records:
        cwd = records[-1].get("cwd")
        session = resume_id(records[-1].get("command") or [])
        if session:
            edits, last_cwd = read_transcripts(session)
            cwd = last_cwd or cwd
    if not cwd:
        pwd = _rex_json(block, "pwd").get("pwd") or ""
        cwd = unquote(re.sub(r"^file://[^/]*", "", pwd)) or None
    return Session(Path(cwd) if cwd else None, edits)


# Repositories

@lru_cache(maxsize=None)
def repo_root(folder: Path) -> Optional[Path]:
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    out = run("git", "-C", str(folder), "rev-parse", "--show-toplevel").strip()
    return Path(out) if out else None


def repo_of(path: Path) -> Optional[Path]:
    return repo_root(path if path.is_dir() else path.parent)


def repos_in(folder: Path) -> List[Path]:
    try:
        return sorted(d for d in folder.iterdir() if d.is_dir() and (d / ".git").exists())
    except OSError:
        return []


def workspace_of(repo: Path) -> Optional[Path]:
    """The folder holding `repo` when it holds 2 to 6 repositories, such as a multi-repo worktree."""
    return repo.parent if len(repos_in(repo.parent)) in WORKSPACE_REPOS else None


def search_root(session: Session) -> Optional[Path]:
    """The workspace or repository of the newest edit, else of the session folder."""
    for path in session.edits + ([session.cwd] if session.cwd else []):
        repo = repo_of(path)
        if repo:
            return workspace_of(repo) or repo
    return session.cwd


def repo_context(repo: Path) -> str:
    """Names the worktree or workspace folder, so two checkouts of one repository stay apart."""
    if workspace_of(repo) or (repo / ".git").is_file():
        return "worktree" if repo.parent.name == "worktrees" else repo.parent.name
    return ""


# Git state

@dataclass
class FileChange:
    status: str  # "M", "+", "D", or "" for committed
    added: Optional[int]
    deleted: Optional[int]


@dataclass
class Repo:
    path: Path
    name: str
    context: str
    changes: Dict[Path, FileChange]


def status_tag(xy: str) -> str:
    if "D" in xy:
        return "D"
    if "?" in xy or "A" in xy:
        return "+"
    return "M"


def parse_status(out: str) -> Dict[str, str]:
    """`git status --porcelain -z` to {path: tag}; skips nested repositories and rename sources."""
    status, fields, i = {}, out.split("\0"), 0
    while i < len(fields):
        field = fields[i]
        i += 1
        if len(field) < 4:
            continue
        xy, path = field[:2], field[3:]
        if xy[0] in "RC":
            i += 1
        if not path.endswith("/"):
            status[path] = status_tag(xy)
    return status


def parse_numstat(out: str) -> Dict[str, Tuple[Optional[int], Optional[int]]]:
    """`git diff --numstat -z` to {path: (added, deleted)}, None for binary files."""
    stats, fields, i = {}, out.split("\0"), 0
    while i < len(fields):
        parts = fields[i].split("\t")
        i += 1
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        if not path:
            path, i = fields[i + 1] if i + 1 < len(fields) else "", i + 2
        if path:
            stats[path] = (None if added == "-" else int(added), None if deleted == "-" else int(deleted))
    return stats


def count_lines(path: Path) -> Optional[int]:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return None if b"\0" in data[:8192] else data.count(b"\n")


def load_repo(path: Path) -> Repo:
    status = parse_status(run("git", "-C", str(path), "status", "--porcelain", "-z", "--untracked-files=all"))
    stats = parse_numstat(run("git", "-C", str(path), "diff", "HEAD", "--numstat", "-z"))
    changes = {}
    for rel, tag in status.items():
        added, deleted = stats.get(rel, (None, None))
        if tag == "+" and rel not in stats:
            added, deleted = count_lines(path / rel), 0
        changes[path / rel] = FileChange(tag, added, deleted)
    return Repo(path, path.name, repo_context(path), changes)


def session_repos(session: Session) -> List[Repo]:
    """Repositories of the edits and the session folder, plus their workspace siblings."""
    found: Dict[Path, None] = {}
    for path in session.edits + ([session.cwd] if session.cwd else []):
        repo = repo_of(path)
        if repo:
            found[repo] = None
            ws = workspace_of(repo)
            for sibling in repos_in(ws) if ws else []:
                found[sibling] = None
    return [load_repo(p) for p in found]


# Changed files picker

def _owner(path: Path, repos: List[Repo]) -> Optional[Repo]:
    owners = [r for r in repos if str(path).startswith(str(r.path) + "/")]
    return max(owners, key=lambda r: len(str(r.path)), default=None)


def change_rows(repos: List[Repo], edits: List[Path]) -> List[str]:
    """fzf rows "TARGET<TAB>DISPLAY": one header per repository, Claude edits first in each."""
    edited = set(edits)
    ordered = list(dict.fromkeys(edits + [p for r in repos for p in r.changes if p not in edited]))
    groups: Dict[Optional[Path], List[Path]] = {}
    for path in ordered:
        owner = _owner(path, repos)
        groups.setdefault(owner.path if owner else None, []).append(path)
    by_path = {r.path: r for r in repos}
    rows = []
    for key, paths in groups.items():
        repo = by_path.get(key)
        changes = repo.changes if repo else {}
        rows.append(_change_header(repo, [changes.get(p) for p in paths]))
        for path in paths:
            rows.append(_change_row(path, repo, changes.get(path), path in edited))
    return rows


def _change_header(repo: Optional[Repo], changes: List[Optional[FileChange]]) -> str:
    name = repo.name if repo else "other files"
    added = sum(c.added or 0 for c in changes if c)
    deleted = sum(c.deleted or 0 for c in changes if c)
    context = f" · {repo.context}" if repo and repo.context else ""
    stats = f"  {paint('32', f'+{added}')} {paint('31', f'-{deleted}')}" if added + deleted else ""
    target = f"repo:{repo.path}" if repo else ""
    return f"{target}\t{paint('1;' + color(name), '▍' + name)}{paint('2', context + ' · ' + plural(len(changes), 'file'))}{stats}"


def _change_row(path: Path, repo: Optional[Repo], change: Optional[FileChange], edited: bool) -> str:
    tags = {"": paint("2", "✓"), "D": paint("31", "D"), "+": paint("32", "+"), "M": paint("33", "M")}
    rel = str(path.relative_to(repo.path)) if repo else str(path).replace(str(Path.home()), "~", 1)
    name, folder = split_name(rel)
    added = deleted = ""
    if change and change.added is not None:
        added = f"+{change.added}"
        deleted = f"-{change.deleted}" if change.deleted else ""
    elif change and change.status != "D":
        added = "bin"
    bar = paint(color(repo.name if repo else "other files"), "▎")
    who = paint("35", "●") if edited else " "
    return (f"{path}\t{bar} {who} {tags[change.status if change else '']} "
            f"{paint('32', f'{added:>6}')} {paint('31', f'{deleted:>5}')}  {name}  {paint('2', folder)}")


def preview_change(target: str) -> None:
    if not target:
        return
    if target.startswith("repo:"):
        repo = target[5:]
        subprocess.run(["git", "-C", repo, "-c", "color.ui=always", "status", "-sb"])
        print()
        subprocess.run(["git", "-C", repo, "diff", "HEAD", "--color=always",
                        f"--stat={os.environ.get('FZF_PREVIEW_COLUMNS', '100')}"], stderr=subprocess.DEVNULL)
        return
    path = Path(target)
    diff = run("git", "-C", str(path.parent), "--no-pager", "diff", "HEAD", "--", path.name) \
        if path.parent.is_dir() else ""
    if diff:
        subprocess.run(["delta", "--paging=never", f"--width={os.environ.get('FZF_PREVIEW_COLUMNS', '100')}",
                        f"--syntax-theme={SYNTAX_THEME}",
                        "--file-style=omit", "--line-numbers", "--hunk-header-style=line-number syntax",
                        "--hunk-header-decoration-style=blue box"], input=diff, text=True)
    elif path.is_file():
        subprocess.run(["bat", "--color=always", f"--theme={SYNTAX_THEME}", "--style=numbers,changes",
                        "--paging=never", str(path)])
    else:
        print("(deleted)")


def first_changed_line(path: Path) -> int:
    diff = run("git", "-C", str(path.parent), "diff", "-U0", "HEAD", "--", path.name) if path.parent.is_dir() else ""
    found = re.search(r"^@@ -\d+(?:,\d+)? \+(\d+)", diff, re.M)
    return max(int(found.group(1)), 1) if found else 1


def pick_changes(block: str) -> None:
    """Loops: Enter edits the picked files in the terminal editor, then the list comes back refreshed."""
    session = pane_session(block)
    query = ""
    while True:
        rows = change_rows(session_repos(session), session.edits)
        if not rows:
            return fail("No changed files found for this pane.")
        picked = _fzf(rows, [
            "-m", "--prompt", "Changes > ", "--query", query,
            "--header", f"● Claude  M modified  + new  D deleted  ✓ committed\n{KEYS_HELP}   tab: select",
            "--preview", f"{PYTHON} {shlex.quote(str(SELF))} preview-change {{1}}",
            "--preview-window", "right,60%",
            "--bind", "ctrl-/:change-preview-window(down,75%|hidden|right,60%)",
        ])
        if not picked:
            return
        query = picked.query
        paths = [Path(r.split("\t")[0]) for r in picked.rows]
        paths = [p for p in paths if p.exists()]
        for path in paths:
            if picked.key == "ctrl-o":
                open_in_ide(path, first_changed_line(path))
            else:
                edit(path, first_changed_line(path))
        if picked.key == "ctrl-o" and paths:
            return


# Find in files picker

def highlight(text: str, spans: List[Tuple[int, int]]) -> str:
    """Highlights byte spans in one line and trims it around the first match."""
    data = text.rstrip("\n").encode("utf-8", "replace")
    stripped = data.lstrip()
    shift = len(data) - len(stripped)
    spans = [(s - shift, e - shift) for s, e in spans if s >= shift]
    start = max(0, spans[0][0] - 60) if spans and len(stripped) > LINE_WIDTH else 0
    end = start + LINE_WIDTH
    out, pos = [], start
    for s, e in spans:
        s, e = max(s, start), min(e, end)
        if s >= e:
            continue
        out.append(stripped[pos:s].decode("utf-8", "ignore"))
        out.append(paint("1;33", stripped[s:e].decode("utf-8", "ignore")))
        pos = e
    out.append(stripped[pos:end].decode("utf-8", "ignore"))
    return ("…" if start else "") + "".join(out) + ("…" if len(stripped) > end else "")


def query_matcher(query: str):
    """Smart-case regex like ripgrep: case-insensitive unless the query has an uppercase letter."""
    flags = 0 if any(c.isupper() for c in query) else re.IGNORECASE
    try:
        return re.compile(query, flags).search
    except re.error:
        return re.compile(re.escape(query), flags).search


def _is_regex(query: str) -> bool:
    """Whether `query` is a valid pattern; otherwise it is searched as plain text, as typed."""
    try:
        re.compile(query)
    except re.error:
        return False
    return True


def _repo_dir(root: Path, rel: str, cache: Dict[str, Optional[Path]]) -> Optional[Path]:
    """The repository under `root` holding the relative path `rel`, found by its .git entry."""
    folder = rel.rpartition("/")[0]
    if folder not in cache:
        here = root / folder if folder else root
        if (here / ".git").exists():
            cache[folder] = here
        elif folder:
            cache[folder] = _repo_dir(root, folder, cache)
        else:
            cache[folder] = None
    return cache[folder]


def search_rows(root: Path, files: List[str], matches: List[dict], query: str) -> List[str]:
    """fzf rows "PATH<TAB>LINE<TAB>DISPLAY" grouped by repository: folders, file names, then content."""
    found = query_matcher(query)
    cache: Dict[str, Optional[Path]] = {}
    groups: Dict[Path, Dict[str, list]] = {}

    def group(rel: str, is_dir: bool = False) -> Tuple[Dict[str, list], str, str]:
        key = _repo_dir(root, rel + "/." if is_dir else rel, cache) or root
        prefix = "" if key == root else str(key.relative_to(root)) + "/"
        inner = rel[len(prefix):] if rel.startswith(prefix) else rel
        return groups.setdefault(key, {"folders": [], "names": [], "hits": []}), inner, key.name

    folder_files: Dict[str, int] = {}
    for path in files:
        parts = path.split("/")[:-1]
        for i in range(len(parts)):
            folder = "/".join(parts[:i + 1])
            folder_files[folder] = folder_files.get(folder, 0) + 1
    folders = [f for f in sorted(folder_files) if found(f.rpartition("/")[2])][:MAX_NAME_MATCHES]
    for folder in folders:
        bucket, rel, proj = group(folder, is_dir=True)
        name, parent = split_name(rel)
        bucket["folders"].append(
            f"{folder}\t0\t{paint(color(proj), '▎')} {paint('1;34', name + '/')}  "
            f"{paint('2', (parent + '  ' if parent else '') + '(folder · ' + plural(folder_files[folder], 'file') + ')')}")
    for path in [p for p in sorted(files) if found(p.rpartition("/")[2])][:MAX_NAME_MATCHES]:
        bucket, rel, proj = group(path)
        name, parent = split_name(rel)
        bucket["names"].append(
            f"{path}\t1\t{paint(color(proj), '▎')} {paint('1;36', name)}  {paint('2', parent + '  (name)')}")
    for match in sorted(matches, key=lambda m: (m["data"]["path"]["text"], m["data"]["line_number"])):
        data = match["data"]
        path, line = data["path"]["text"], data["line_number"]
        bucket, rel, proj = group(path)
        name, parent = split_name(rel)
        text = highlight(data["lines"]["text"], [(m["start"], m["end"]) for m in data["submatches"]])
        bucket["hits"].append((path, (
            f"{path}\t{line}\t{paint(color(proj), '▎')} {paint('36', name)}{paint('2', f':{line}')}  "
            f"{text}  {paint('2', parent)}")))
    rows = []
    for key in sorted(groups, key=lambda k: str(k)):
        bucket = groups[key]
        context = repo_context(key) if (key / ".git").exists() else ""
        summary = f" · {context}" if context else ""
        if bucket["folders"]:
            summary += " · " + plural(len(bucket["folders"]), "folder")
        if bucket["names"]:
            summary += " · " + plural(len(bucket["names"]), "name")
        if bucket["hits"]:
            hit_files = len({p for p, _ in bucket["hits"]})
            summary += f" · {plural(len(bucket['hits']), 'match', 'es')} in {plural(hit_files, 'file')}"
        rows.append(f"\t\t{paint('1;' + color(key.name), '▍' + key.name)}{paint('2', summary)}")
        rows += bucket["folders"] + bucket["names"] + [row for _, row in bucket["hits"]]
    return rows


def browse_rows(root: Path, files: List[str]) -> List[str]:
    """Rows shown before anything is typed: the files under `root`, grouped by repository."""
    cache: Dict[str, Optional[Path]] = {}
    groups: Dict[Path, List[str]] = {}
    for path in sorted(files)[:MAX_BROWSE_FILES]:
        key = _repo_dir(root, path, cache) or root
        prefix = "" if key == root else str(key.relative_to(root)) + "/"
        name, parent = split_name(path[len(prefix):])
        groups.setdefault(key, []).append(
            f"{path}\t1\t{paint(color(key.name), '▎')} {name}  {paint('2', parent)}")
    rows = []
    for key in sorted(groups, key=str):
        context = repo_context(key) if (key / ".git").exists() else ""
        summary = (f" · {context}" if context else "") + " · " + plural(len(groups[key]), "file")
        rows.append(f"\t\t{paint('1;' + color(key.name), '▍' + key.name)}{paint('2', summary)}")
        rows += groups[key]
    if len(files) > MAX_BROWSE_FILES:
        rows.append(f"\t\t{paint('2', f'… {len(files) - MAX_BROWSE_FILES} more files, type to search')}")
    return rows


# Hidden folders such as .worktree are searched; .git and nested Claude worktrees are not.
RG_SCOPE = ["--hidden", "--glob", "!.git", "--glob", "!.claude"]


def _rg_files(root: Path) -> List[str]:
    return run("rg", "--files", *RG_SCOPE, cwd=root).splitlines()


def _rg_matches(root: Path, query: str) -> List[dict]:
    try:
        literal = ["--fixed-strings"] if not _is_regex(query) else []
        proc = subprocess.Popen(["rg", "--json", "--smart-case", *literal, *RG_SCOPE, "--", query],
                                cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, errors="replace")
    except FileNotFoundError:
        return []
    matches = []
    for line in proc.stdout:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if item.get("type") == "match" and "text" in item["data"]["lines"] and "text" in item["data"]["path"]:
            matches.append(item)
            if len(matches) >= MAX_CONTENT_MATCHES:
                proc.kill()
                break
    proc.wait()
    return matches


def print_search_rows(root: Path, query: str) -> None:
    files = _rg_files(root)
    rows = search_rows(root, files, _rg_matches(root, query), query) if query else browse_rows(root, files)
    try:
        sys.stdout.write("".join(r + "\n" for r in rows))
        sys.stdout.flush()
    except BrokenPipeError:
        # fzf dropped this reload because the query changed again.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def pick_find(block: str) -> None:
    root = search_root(pane_session(block))
    if not root or not root.is_dir():
        return fail("No folder found for this pane.")
    home = str(Path.home())
    query = ""
    while True:
        picked = _fzf(None, [
            "--disabled", "--prompt", "Find > ", "--query", query,
            "--header", f"{str(root).replace(home, '~', 1)}   folders, names and content\n{KEYS_HELP}",
            "--bind", f"start,change:reload:sleep 0.15; {PYTHON} {shlex.quote(str(SELF))} search-rows "
                      f"{shlex.quote(str(root))} {{q}} || true",
            "--bind", "ctrl-/:change-preview-window(down,75%|hidden|right,50%)",
            "--preview", "if [ -d {1} ]; then ls -1p {1} | head -200; "
                         f"elif [ -n {{1}} ]; then bat --color=always --theme={shlex.quote(SYNTAX_THEME)} "
                         "--style=numbers --highlight-line {2} {1}; fi",
            "--preview-window", "right,50%,+{2}+3/3,~3",
        ], cwd=root, with_nth="3")
        if not picked:
            return
        query = picked.query
        path, line = (picked.rows[0].split("\t")[:2] + [""])[:2] if picked.rows else ("", "")
        if not path:
            continue
        target = root / path
        if picked.key == "ctrl-o":
            if target.is_dir():
                run("open", str(target))
            else:
                open_in_ide(target, max(int(line or 1), 1))
            return
        edit(target, None if target.is_dir() else max(int(line or 1), 1))


# Shared

@dataclass
class Picked:
    query: str
    key: str  # "" for enter, else the --expect key pressed
    rows: List[str]


def _fzf(rows: Optional[List[str]], args: List[str], cwd: Optional[Path] = None,
         with_nth: str = "2") -> Optional[Picked]:
    """Runs fzf over `rows` (none: rows come from a reload binding). None when closed with Esc."""
    command = ["fzf", "--ansi", "--layout=reverse", "--delimiter", "\t", "--with-nth", with_nth,
               "--print-query", "--expect", "ctrl-o"] + args
    done = subprocess.run(command, cwd=cwd, stdout=subprocess.PIPE, text=True,
                          input="".join(r + "\n" for r in rows) if rows is not None else None,
                          stdin=None if rows is not None else subprocess.DEVNULL)
    if done.returncode not in (0, 1):
        return None
    lines = done.stdout.split("\n")
    return Picked(lines[0], lines[1] if len(lines) > 1 else "", [r for r in lines[2:] if r])


COLON_LINE_EDITORS = {"hx", "helix", "micro", "subl", "zed"}


def editor_command(path: Path, line: Optional[int], env=os.environ, home: Path = Path.home(),
                   which=shutil.which) -> List[str]:
    """The command that edits `path` at `line`: $TREX_EDITOR, $VISUAL, $EDITOR, else nvim, else vim."""
    default = "nvim" if which("nvim") else "vim"
    command = shlex.split(env.get("TREX_EDITOR") or env.get("VISUAL") or env.get("EDITOR") or default)
    name = Path(command[0]).name
    if name == "vim" and not (home / ".vimrc").exists() and not (home / ".vim" / "vimrc").exists():
        command += ["-c", "syntax on", "-c", "set number"]
    if line is None:
        return command + [str(path)]
    if name in COLON_LINE_EDITORS:
        return command + [f"{path}:{line}"]
    if name == "code":
        return command + ["-g", f"{path}:{line}"]
    return command + [f"+{line}", str(path)]


def edit(path: Path, line: Optional[int]) -> None:
    """Edits in this terminal and waits, so the picker comes back when the editor quits."""
    try:
        subprocess.run(editor_command(path, line))
    except FileNotFoundError as error:
        fail(f"Editor not found: {error.filename}. Set TREX_EDITOR.")


def open_in_ide(path: Path, line: int) -> None:
    """Opens at the line: Xcode for Apple sources, Android Studio for Gradle projects, else `open`."""
    repo = repo_of(path)
    if path.suffix in XCODE_SUFFIXES:
        run("xed", "--line", str(line), str(path))
    elif repo and any(repo.glob("settings.gradle*")) and ANDROID_STUDIO.exists():
        subprocess.Popen([str(ANDROID_STUDIO), "--line", str(line), str(path)], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    else:
        run("open", str(path))


def main(argv: List[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    command, args = argv[1], argv[2:]
    if command in ("changes", "find"):
        missing = [t for t in REQUIRED_TOOLS if not shutil.which(t)]
        if missing:
            fail("Missing tools: " + " ".join(missing) + ". See the README.")
            return 1
    handlers = {
        "changes": lambda: pick_changes(args[0]),
        "find": lambda: pick_find(args[0]),
        "root": lambda: print(search_root(pane_session(args[0])) or ""),
        "changes-rows": lambda: print("\n".join(change_rows(*_session_change_args(args[0])))),
        "preview-change": lambda: preview_change(args[0] if args else ""),
        "search-rows": lambda: print_search_rows(Path(args[0]), args[1] if len(args) > 1 else ""),
    }
    if command not in handlers:
        print(__doc__)
        return 2
    handlers[command]()
    return 0


def _session_change_args(block: str) -> Tuple[List[Repo], List[Path]]:
    session = pane_session(block)
    return session_repos(session), session.edits


if __name__ == "__main__":
    sys.exit(main(sys.argv))
