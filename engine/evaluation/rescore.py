"""Recompute deterministic answer metrics from a saved results file (no model calls).

Used after fixing the citation scorer: answers and judge verdicts are reused as stored; only citation
extraction/validation and the summaries are recomputed.
    venv/Scripts/python -m evaluation.rescore answers_full
"""
from __future__ import annotations

import json
import sys

from evaluation import metrics as M
from evaluation.fixtures import EVAL_DIR, materialize
from evaluation.report import render_report
from evaluation.run import _clean, citation_metrics, file_line_counts, summarize


def main(name: str) -> None:
    path = EVAL_DIR / "results" / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    counts: dict[str, dict[str, int]] = {}
    for run in data["runs"]:
        for q in run["questions"]:
            if "answer" not in q:
                continue
            repo = q["repo"]
            counts.setdefault(repo, file_line_counts(materialize(repo)))
            a = q["answer"]
            if a["citation_source"] == "prose-extracted" and a.get("system_abstained") is None:
                a["citations"] = M.resolve_prose_citations(M.extract_prose_citations(a["text"]), counts[repo])
            elif a["citation_source"] == "prose-extracted":
                a["citations"], a["citation_source"] = [], "system"   # new pipeline that cited nothing
            ctx = [{"file_path": s.split(":")[0], "start_line": int(s.split(":")[1].split("-")[0]),
                    "end_line": int(s.split(":")[1].split("-")[1].split(" ")[0])} for s in q["retrieval"]["context_chunks"]]
            gold = {"expected_files": q["expected_files"], "related_files": [], "answerable": q["answerable"]}
            gold["related_files"] = next((x.get("related_files", []) for x in _questions() if x["id"] == q["id"]), [])
            a["citations_eval"] = citation_metrics(gold, a["citations"], ctx, counts[repo])
        run["summary"] = summarize(run["questions"])
    data["rescored"] = "deterministic citation metrics recomputed by evaluation/rescore.py"
    path.write_text(json.dumps(_clean(data), indent=2), encoding="utf-8")
    (EVAL_DIR / "reports" / f"{name}.md").write_text(render_report(_clean(data)), encoding="utf-8")
    print(f"rescored {path}")


_Q: list | None = None


def _questions() -> list:
    global _Q
    if _Q is None:
        _Q = json.loads((EVAL_DIR / "dataset" / "questions.json").read_text(encoding="utf-8"))["questions"]
    return _Q


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "answers_full")
