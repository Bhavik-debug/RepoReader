"""Citation construction and validation. The LLM never produces citation metadata.

Flow:
  1. Before generation, every context chunk is validated against the stored (redacted) source file:
     the path must be in the index manifest, 1 <= start <= end <= line_count, and the chunk text must equal
     those exact lines (sha256). Chunks that fail are dropped, so the model can only cite verified sources.
  2. The model cites sources only by marker ([S3]). After generation the backend maps markers back to the
     verified chunk metadata (path, lines, symbol). Markers that do not correspond to a source are reported
     as invalid; file paths the answer mentions that are not in the index are reported as unverified.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from answer.prompt import ABSTAIN_MARKER

_MARKER_RE = re.compile(r"\[(S\d+(?:\s*[,;]\s*S?\d+)*)\]")
_PATH_RE = re.compile(r"(?<![\w/.\-])((?:[\w.\-]+/)+[\w.\-]+\.[A-Za-z0-9]{1,8}|[\w\-]+\.(?:py|js|jsx|ts|tsx|go|java|rb|rs|"
                      r"json|ya?ml|toml|css|html|md|sql|sh))(?![\w/])")


@dataclass
class CitationCheck:
    ok: bool
    reason: str | None = None


def validate_chunk(chunk: dict, manifest: dict, read_source) -> CitationCheck:
    path = chunk.get("file_path")
    info = manifest.get("files", {}).get(path)
    if info is None:
        return CitationCheck(False, "file_not_indexed")
    s, e = chunk.get("start_line"), chunk.get("end_line")
    if not isinstance(s, int) or not isinstance(e, int) or s < 1 or e < s or e > info["lines"]:
        return CitationCheck(False, "line_range_out_of_bounds")
    try:
        text = read_source(path)
    except (FileNotFoundError, PermissionError, OSError):
        return CitationCheck(False, "source_missing")
    lines = text.splitlines(keepends=True)
    if e > len(lines):
        return CitationCheck(False, "line_range_out_of_bounds")
    actual = "".join(lines[s - 1:e])
    expected_sha = chunk.get("content_sha") or hashlib.sha256(chunk.get("raw_code_content", "").encode()).hexdigest()
    if hashlib.sha256(actual.encode("utf-8")).hexdigest() != expected_sha:
        return CitationCheck(False, "content_mismatch")
    return CitationCheck(True)


def citation_record(index: int, chunk: dict) -> dict:
    return {
        "index": index,
        "marker": f"S{index}",
        "file_path": chunk["file_path"],
        "file_name": chunk["file_path"].rsplit("/", 1)[-1],
        "start_line": chunk["start_line"],
        "end_line": chunk["end_line"],
        "symbol_name": chunk.get("symbol_name"),
        "symbol_type": chunk.get("symbol_type"),
        "language": chunk.get("language"),
        "raw_code_content": chunk.get("raw_code_content", ""),
        "cited": False,
    }


def parse_markers(text: str) -> list[int]:
    out: list[int] = []
    for m in _MARKER_RE.finditer(text):
        for part in re.split(r"[,;]", m.group(1)):
            digits = re.sub(r"\D", "", part)
            if digits:
                n = int(digits)
                if n not in out:
                    out.append(n)
    return out


@dataclass
class AnswerValidation:
    cited: list[int] = field(default_factory=list)
    invalid_markers: list[str] = field(default_factory=list)
    unverified_paths: list[str] = field(default_factory=list)
    abstained: bool = False
    uncited: bool = False

    def to_dict(self) -> dict:
        return {"cited": self.cited, "invalid_markers": self.invalid_markers,
                "unverified_paths": self.unverified_paths, "abstained": self.abstained, "uncited": self.uncited}


def _path_known(mention: str, indexed: set[str]) -> bool:
    if mention in indexed:
        return True
    # bare file names / partial paths: accept if they are a suffix of an indexed path
    return any(p.endswith("/" + mention) for p in indexed)


def validate_answer(text: str, citations: list[dict], indexed_paths: set[str]) -> AnswerValidation:
    v = AnswerValidation()
    v.abstained = text.lstrip().startswith(ABSTAIN_MARKER)
    n = len(citations)
    for idx in parse_markers(text):
        if 1 <= idx <= n:
            v.cited.append(idx)
        else:
            v.invalid_markers.append(f"S{idx}")
    for m in _PATH_RE.finditer(_strip_code_blocks(text)):
        p = m.group(1).strip("./")
        if p and not _path_known(p, indexed_paths) and p not in v.unverified_paths:
            # ignore URLs / domains and package names that look like files (e.g. "express.js", "Node.js")
            if re.match(r"^(www\.|https?)", p) or p.lower() in {"node.js", "express.js", "next.js", "vue.js", "react.js"}:
                continue
            v.unverified_paths.append(p)
    v.uncited = not v.abstained and not v.cited and n > 0
    return v


def _strip_code_blocks(text: str) -> str:
    return re.sub(r"```.*?```", " ", text, flags=re.DOTALL)


def apply_validation(citations: list[dict], v: AnswerValidation) -> list[dict]:
    for c in citations:
        c["cited"] = c["index"] in v.cited
    return citations
