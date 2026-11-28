"""Structure-aware chunking.

For parsed languages, chunks follow code structure:
  1. Every top-level unit (function, class, component, Express route registration, schema) is a candidate chunk.
  2. A unit larger than MAX_CHARS is split recursively into its children (methods, nested handlers); the code
     between children (class header, component state/hooks, JSX) becomes `segment` chunks of the parent.
  3. A unit with no children that is still too large is split with the line-window splitter, keeping its
     symbol metadata (`part` i/n).
  4. Module-level code outside any unit (imports, constants, app setup) is grouped into `module` chunks.
  5. Adjacent tiny units (< MIN_CHARS) are merged so the index is not flooded with 2-line chunks.
Unparsed languages fall back to the line-window splitter (same strategy as the original system).

Each chunk's text is exactly lines [start_line, end_line] of the (redacted) file, which is what makes
citation validation possible.
"""
from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import dataclass, field

from indexing.parsers import ParsedFile, Symbol

MAX_CHARS = int(os.getenv("CHUNK_MAX_CHARS", "2400"))
MIN_CHARS = int(os.getenv("CHUNK_MIN_CHARS", "350"))
WINDOW_CHARS = int(os.getenv("CHUNK_WINDOW_CHARS", "1500"))
WINDOW_OVERLAP = int(os.getenv("CHUNK_WINDOW_OVERLAP", "300"))
CHUNK_NAMESPACE = uuid.UUID("6f1c1f8e-5d0a-4b8e-9a51-6a3c2f0b7e11")


@dataclass
class Chunk:
    repo_id: str
    file_path: str
    language: str
    start_line: int
    end_line: int
    content: str
    symbol_name: str | None = None
    symbol_type: str = "module"
    parent_symbol: str | None = None
    symbols: list[str] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    part: str | None = None

    @property
    def content_sha(self) -> str:
        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()

    @property
    def emb_sha(self) -> str:
        """Hash of exactly what gets embedded; equal hashes => the stored vector can be reused."""
        return hashlib.sha256(self.embedding_text().encode("utf-8")).hexdigest()

    @property
    def id(self) -> str:
        key = f"{self.repo_id}:{self.file_path}:{self.start_line}:{self.end_line}:{self.content_sha}"
        return str(uuid.uuid5(CHUNK_NAMESPACE, key))

    @property
    def label(self) -> str:
        if not self.symbol_name:
            return f"{self.symbol_type}"
        q = f"{self.parent_symbol}.{self.symbol_name}" if self.parent_symbol and self.symbol_type != "segment" else self.symbol_name
        return f"{self.symbol_type} {q}" + (f" (part {self.part})" if self.part else "")

    def embedding_text(self) -> str:
        """What gets embedded / lexically indexed: structural header + code."""
        header = f"File: {self.file_path}\nLanguage: {self.language}\n"
        if self.symbol_name:
            header += f"Symbol: {self.label}\n"
        if len(self.symbols) > 1:
            header += f"Contains: {', '.join(self.symbols[:12])}\n"
        return header + self.content

    def payload(self) -> dict:
        return {
            "chunk_id": self.id, "repo_id": self.repo_id, "file_path": self.file_path,
            "file_name": os.path.basename(self.file_path), "language": self.language,
            "start_line": self.start_line, "end_line": self.end_line, "symbol_name": self.symbol_name,
            "symbol_type": self.symbol_type, "parent_symbol": self.parent_symbol, "symbols": self.symbols[:30],
            "imports": self.imports[:30], "part": self.part, "content_sha": self.content_sha,
            "emb_sha": self.emb_sha,
            "raw_code_content": self.content,
        }


def _slice(lines: list[str], start: int, end: int) -> str:
    return "".join(lines[start - 1:end])


def window_ranges(lines: list[str], start: int, end: int, size: int = WINDOW_CHARS,
                  overlap: int = WINDOW_OVERLAP) -> list[tuple[int, int]]:
    """Line-aligned sliding windows over lines[start..end] (1-based, inclusive)."""
    out: list[tuple[int, int]] = []
    cur_start, cur_len = start, 0
    i = start
    while i <= end:
        cur_len += len(lines[i - 1])
        if cur_len >= size:
            out.append((cur_start, i))
            # carry trailing lines into the next window while they fit in the overlap budget
            back, j = 0, i
            while j > cur_start and back + len(lines[j - 1]) <= overlap:
                back += len(lines[j - 1])
                j -= 1
            nxt = j + 1 if j < i else i + 1
            if nxt <= cur_start:
                nxt = i + 1
            cur_start, cur_len = nxt, sum(len(lines[k - 1]) for k in range(nxt, i + 1))
        i += 1
    if cur_start <= end and _slice(lines, cur_start, end).strip():
        if not out or out[-1][1] < end:
            out.append((cur_start, end))
    return out


@dataclass
class _Unit:
    start: int
    end: int
    name: str | None
    kind: str
    parent: str | None
    children: list[Symbol]


def _route_units(pf: ParsedFile) -> list[Symbol]:
    return [Symbol(f"{r['method']} {r['path']}", "route", r["start_line"], r["end_line"]) for r in pf.routes
            if r.get("framework") == "express"]


def _top_units(pf: ParsedFile) -> list[Symbol]:
    """Top-level symbols + Express route registrations, non-overlapping, sorted."""
    units = sorted(pf.symbols + _route_units(pf), key=lambda s: (s.start_line, -s.end_line))
    out: list[Symbol] = []
    for u in units:
        if out and u.start_line <= out[-1].end_line:  # contained in / overlapping the previous unit
            continue
        out.append(u)
    return out


class _Builder:
    def __init__(self, repo_id: str, pf: ParsedFile, lines: list[str]):
        self.repo_id, self.pf, self.lines = repo_id, pf, lines
        self.chunks: list[Chunk] = []
        # every definition (incl. nested methods/handlers and Express routes) by start line
        self.defs = sorted([(s.start_line, s.name) for s in pf.flat_symbols()] +
                           [(r.start_line, r.name) for r in _route_units(pf)])

    def names_in(self, start: int, end: int) -> list[str]:
        return [n for ln, n in self.defs if start <= ln <= end]

    def make(self, start: int, end: int, name: str | None, kind: str, parent: str | None,
             symbols: list[str] | None = None, part: str | None = None) -> None:
        content = _slice(self.lines, start, end)
        if not content.strip():
            return
        names = _dedupe_names(([name] if name else []) + (symbols or []) + self.names_in(start, end))
        self.chunks.append(Chunk(self.repo_id, self.pf.path, self.pf.language, start, end, content, name, kind,
                                 parent, names, self.pf.imports, part))

    def size(self, start: int, end: int) -> int:
        return len(_slice(self.lines, start, end))

    def emit_gap(self, start: int, end: int, owner: str | None, kind: str) -> None:
        """Code that belongs to no child unit: windowed if large."""
        if start > end or not _slice(self.lines, start, end).strip():
            return
        ranges = window_ranges(self.lines, start, end) if self.size(start, end) > MAX_CHARS else [(start, end)]
        for s, e in ranges:
            self.make(s, e, owner, kind, None, [owner] if owner else [])

    def emit_symbol(self, sym: Symbol, parent: str | None) -> None:
        start, end = sym.start_line, sym.end_line
        if self.size(start, end) <= MAX_CHARS:
            self.make(start, end, sym.name, sym.kind, parent)
            return
        children = sorted([c for c in sym.children if start <= c.start_line and c.end_line <= end],
                          key=lambda c: c.start_line)
        if children:
            self.emit_sequence(children, start, end, owner=sym.name, gap_kind="segment", parent=sym.name)
            return
        ranges = window_ranges(self.lines, start, end)
        for i, (s, e) in enumerate(ranges, 1):
            self.make(s, e, sym.name, sym.kind, parent, part=f"{i}/{len(ranges)}")

    def emit_sequence(self, units: list[Symbol], start: int, end: int, owner: str | None, gap_kind: str,
                      parent: str | None) -> None:
        """Emit units in [start, end] plus the gaps between them, merging tiny neighbours."""
        pending: list[tuple[int, int, str | None, str]] = []  # (start, end, name, kind) small items to merge

        def flush() -> None:
            if not pending:
                return
            s, e = pending[0][0], pending[-1][1]
            names = [p[2] for p in pending if p[2]]
            real = [p for p in pending if p[3] not in ("segment", "module")]
            if len(pending) == 1:
                p = pending[0]
                self.make(p[0], p[1], p[2] if p[3] not in ("segment", "module") else owner, p[3], parent if p[3] not in ("segment", "module") else None)
            else:
                kind = real[0][3] if len(real) == 1 else ("group" if real else gap_kind)
                name = real[0][2] if len(real) == 1 else (owner if not real else names[0] if names else owner)
                self.make(s, e, name, kind, parent if real else None, _dedupe_names(names) or ([owner] if owner else []))
            pending.clear()

        def add_small(s: int, e: int, name: str | None, kind: str) -> None:
            if pending and self.size(pending[0][0], e) > MAX_CHARS:
                flush()
            pending.append((s, e, name, kind))

        cursor = start
        for u in units:
            if u.start_line > cursor:
                gs, ge = cursor, u.start_line - 1
                if _slice(self.lines, gs, ge).strip():
                    if self.size(gs, ge) < MIN_CHARS:
                        add_small(gs, ge, None, gap_kind)
                    else:
                        flush()
                        self.emit_gap(gs, ge, owner, gap_kind)
            if self.size(u.start_line, u.end_line) < MIN_CHARS:
                add_small(u.start_line, u.end_line, u.name, u.kind)
            elif (pending and all(p[3] == gap_kind for p in pending) and pending[-1][1] == u.start_line - 1
                  and self.size(pending[0][0], u.end_line) <= MAX_CHARS):
                # a small gap right before a unit is usually its leading comment/docblock: keep them together
                gap_start = pending[0][0]
                pending.clear()
                self.emit_symbol(Symbol(u.name, u.kind, gap_start, u.end_line, u.parent, u.calls, u.children), parent)
            else:
                flush()
                self.emit_symbol(u, parent)
            cursor = max(cursor, u.end_line + 1)
        if cursor <= end and _slice(self.lines, cursor, end).strip():
            if self.size(cursor, end) < MIN_CHARS:
                add_small(cursor, end, None, gap_kind)
            else:
                flush()
                self.emit_gap(cursor, end, owner, gap_kind)
        flush()


def _dedupe_names(names: list[str | None]) -> list[str]:
    out: list[str] = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out


def chunk_parsed_file(repo_id: str, pf: ParsedFile, text: str) -> list[Chunk]:
    lines = text.splitlines(keepends=True)
    if not lines:
        return []
    b = _Builder(repo_id, pf, lines)
    units = _top_units(pf) if pf.parser != "none" else []
    if not units:
        for s, e in window_ranges(lines, 1, len(lines)):
            b.make(s, e, None, "block" if pf.parser == "none" else "module", None)
        return b.chunks
    b.emit_sequence(units, 1, len(lines), owner=None, gap_kind="module", parent=None)
    return b.chunks
