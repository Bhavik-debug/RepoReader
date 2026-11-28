"""Reproducible RAG evaluation.

    cd engine
    venv/Scripts/python -m evaluation.run --configs legacy_vector_rerank,hybrid_local_rerank
    venv/Scripts/python -m evaluation.run --configs hybrid_nvidia_rerank --answers --judge

Outputs eval/results/<run>.json (machine-readable, per-question detail) and eval/reports/<run>.md.
Nothing in here fabricates numbers: every metric is computed from the pipeline's actual output.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import math
import os
import sys
import time
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ENGINE_DIR.parent / ".env")

from evaluation import metrics as M  # noqa: E402
from evaluation.fixtures import EVAL_DIR, materialize  # noqa: E402
from evaluation.pipelines import build_pipeline  # noqa: E402

KS = (1, 3, 5, 10)
logger = logging.getLogger("RepoReader.eval")


def load_questions(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["questions"]


def file_line_counts(root: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    for p in root.rglob("*"):
        if p.is_file():
            try:
                with open(p, encoding="utf-8", errors="ignore") as f:
                    counts[p.relative_to(root).as_posix()] = sum(1 for _ in f)
            except OSError:
                pass
    return counts


def retrieval_metrics(q: dict, out) -> dict:
    ranked_files = M.unique_files(out.ranked)
    context_files = M.unique_files(out.context)
    exp, rel = q["expected_files"], q.get("related_files", [])
    row = {
        "ranked_files": ranked_files[:10],
        "context_files": context_files,
        "context_chunks": [f"{c['file_path']}:{c['start_line']}-{c['end_line']}"
                           + (f" ({c.get('symbol_name')})" if c.get("symbol_name") else "") for c in out.context],
        "top_score": out.top_score,
        "context_chars": sum(len(c.get("raw_code_content", "")) for c in out.context),
        "degraded": (out.debug or {}).get("degraded") or [],
        "reranker": (out.debug or {}).get("reranker"),
    }
    if q["answerable"]:
        for k in KS:
            row[f"recall@{k}"] = M.recall_at_k(ranked_files, exp, k)
            row[f"precision@{k}"] = M.precision_at_k(ranked_files, exp, rel, k)
            row[f"ndcg@{k}"] = M.ndcg_at_k(ranked_files, exp, rel, k)
        row["mrr"] = M.mrr(ranked_files, exp)
        row["context_recall"] = M.recall_at_k(context_files, exp, len(context_files) or 1)
        row["symbol_coverage"] = M.symbol_coverage(out.context, q.get("expected_symbols", []))
    return row


def citation_metrics(q: dict, citations: list[dict], context: list[dict], line_counts: dict[str, int]) -> dict:
    """Score the citations the system shows the user."""
    if not citations:
        return {"n_citations": 0}
    relevant = set(q["expected_files"]) | set(q.get("related_files", []))
    valid = correct = grounded = 0
    for c in citations:
        fp, s, e = c["file_path"], c.get("start_line"), c.get("end_line")
        n = line_counts.get(fp)
        ok = n is not None and (s is None or (1 <= s <= (e or s) <= n))
        valid += ok
        correct += fp in relevant
        grounded += any(
            ctx["file_path"] == fp and (s is None or not (e < ctx["start_line"] or s > ctx["end_line"]))
            for ctx in context
        ) if ok else 0
    n = len(citations)
    return {"n_citations": n, "citation_valid_rate": valid / n, "citation_grounded_rate": grounded / n,
            "citation_correct_rate": (correct / n) if q["answerable"] else None}


def summarize(rows: list[dict]) -> dict:
    ans = [r for r in rows if r["answerable"]]
    s: dict = {"n_questions": len(rows), "n_answerable": len(ans)}
    keys = [f"{m}@{k}" for m in ("recall", "precision", "ndcg") for k in KS] + ["mrr", "context_recall", "symbol_coverage"]
    s["context_chars_mean"] = M.mean(r["retrieval"]["context_chars"] for r in rows)
    # queries where a retrieval component failed and the pipeline degraded (e.g. reranker unavailable)
    s["degraded_queries"] = sum(1 for r in rows if r["retrieval"].get("degraded"))
    used = [r["retrieval"].get("reranker") for r in rows if r["retrieval"].get("reranker")]
    s["reranker_used"] = {k: used.count(k) for k in sorted(set(used))}
    for k in keys:
        s[k] = M.mean(r["retrieval"].get(k) for r in ans)
    by_cat: dict[str, list] = {}
    for r in ans:
        by_cat.setdefault(r["category"], []).append(r)
    by_repo: dict[str, list] = {}
    for r in ans:
        by_repo.setdefault(r["repo"], []).append(r)
    s["by_repo"] = {k: {"n": len(v), "mrr": M.mean(x["retrieval"]["mrr"] for x in v),
                        "recall@1": M.mean(x["retrieval"]["recall@1"] for x in v),
                        "context_recall": M.mean(x["retrieval"]["context_recall"] for x in v),
                        "symbol_coverage": M.mean(x["retrieval"]["symbol_coverage"] for x in v)}
                    for k, v in sorted(by_repo.items())}
    s["by_category"] = {c: {"n": len(v), "recall@5": M.mean(x["retrieval"]["recall@5"] for x in v),
                            "mrr": M.mean(x["retrieval"]["mrr"] for x in v),
                            "context_recall": M.mean(x["retrieval"]["context_recall"] for x in v)}
                        for c, v in sorted(by_cat.items())}
    with_ans = [r for r in rows if "answer" in r]
    if with_ans:
        cits = [r["answer"]["citations_eval"] for r in with_ans]
        n_cit = sum(c.get("n_citations", 0) for c in cits)
        def wavg(key):
            tot = sum(c[key] * c["n_citations"] for c in cits if c.get(key) is not None and c.get("n_citations"))
            den = sum(c["n_citations"] for c in cits if c.get(key) is not None and c.get("n_citations"))
            return tot / den if den else float("nan")
        s["answers"] = {
            "n": len(with_ans),
            "n_citations": n_cit,
            "answers_with_citations": sum(1 for c in cits if c.get("n_citations")) / len(with_ans),
            "citation_valid_rate": wavg("citation_valid_rate"),
            "citation_grounded_rate": wavg("citation_grounded_rate"),
            "citation_correct_rate": wavg("citation_correct_rate"),
        }
        judged = [r for r in with_ans if r["answer"].get("judge") and "judge_error" not in r["answer"]["judge"]]
        if judged:
            claims = sum(r["answer"]["judge"]["n_claims"] for r in judged)
            unsup = sum(r["answer"]["judge"]["n_unsupported"] for r in judged)
            s["answers"]["judge"] = {
                "label": "AUTOMATED LLM JUDGE (not human ground truth)",
                "n_judged": len(judged),
                "faithfulness_mean": M.mean(r["answer"]["judge"]["faithfulness"] for r in judged),
                "unsupported_claim_rate": unsup / claims if claims else float("nan"),
            }

        def judged_abstention(r):
            return (r["answer"].get("judge") or {}).get("abstained")
        un = [r for r in with_ans if not r["answerable"] and judged_abstention(r) is not None]
        an = [r for r in with_ans if r["answerable"] and judged_abstention(r) is not None]
        # same signal (automated judge) for every config so baseline and new pipeline are comparable
        s["answers"]["correct_abstention_rate"] = (sum(1 for r in un if judged_abstention(r)) / len(un)) if un else float("nan")
        s["answers"]["false_abstention_rate"] = (sum(1 for r in an if judged_abstention(r)) / len(an)) if an else float("nan")
        # machine-readable INSUFFICIENT_CONTEXT marker (new pipeline only; drives the UI notice)
        unm = [r for r in with_ans if not r["answerable"] and r["answer"].get("system_abstained") is not None]
        s["answers"]["abstention_marker_rate"] = (sum(1 for r in unm if r["answer"]["system_abstained"]) / len(unm)) if unm else None
    return s


def run_config(name: str, questions: list[dict], answers: bool, judge, limit: int | None) -> dict:
    pipe = build_pipeline(name)
    repos = sorted({q["repo"] for q in questions})
    roots = {r: materialize(r) for r in repos}
    line_counts = {r: file_line_counts(roots[r]) for r in repos}
    timings = {}
    for r in repos:
        t = time.time()
        pipe.index(r, roots[r])
        timings[f"index_{r}_s"] = round(time.time() - t, 2)
        logger.info("[%s] indexed %s in %.1fs", name, r, timings[f"index_{r}_s"])

    rows = []
    qs = questions[:limit] if limit else questions
    t_ret = []
    for q in qs:
        t = time.time()
        out = pipe.retrieve(q["repo"], q["question"])
        t_ret.append(time.time() - t)
        row = {"id": q["id"], "repo": q["repo"], "category": q["category"], "answerable": q["answerable"],
               "question": q["question"], "expected_files": q["expected_files"], "retrieval": retrieval_metrics(q, out)}
        if answers:
            try:
                ans = pipe.answer(q["repo"], q["question"], out)
                presented = (ans.citations if ans.citations is not None
                             else M.resolve_prose_citations(M.extract_prose_citations(ans.text), line_counts[q["repo"]]))
                row["answer"] = {
                    "text": ans.text,
                    "citation_source": "system" if ans.citations is not None else "prose-extracted",
                    "citations": presented,
                    "citations_eval": citation_metrics(q, presented, out.context, line_counts[q["repo"]]),
                    "system_abstained": ans.abstained,
                    "meta": ans.meta,
                }
                if judge:
                    row["answer"]["judge"] = judge.grade(q["question"], out.context, ans.text)
            except Exception as exc:  # noqa: BLE001 - record, don't abort the whole run
                row["answer_error"] = f"{type(exc).__name__}: {exc}"
                logger.error("[%s] %s answer failed: %s", name, q["id"], exc)
        rows.append(row)
        logger.info("[%s] %s R@5=%s ctx=%s", name, q["id"], row["retrieval"].get("recall@5"),
                    row["retrieval"]["context_files"])
    timings["retrieve_mean_s"] = round(sum(t_ret) / len(t_ret), 3) if t_ret else None
    return {"config": name.split("@")[0] + (f" @{name.split('@')[1].split('/')[-1]}" if "@" in name else ""), "describe": getattr(pipe, "describe", lambda: {})(), "timings": timings,
            "summary": summarize(rows), "questions": rows}


def _clean(o):
    if isinstance(o, float) and math.isnan(o):
        return None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--configs", required=True, help="comma-separated pipeline names")
    ap.add_argument("--dataset", default=str(EVAL_DIR / "dataset" / "questions.json"))
    ap.add_argument("--answers", action="store_true", help="also generate answers with the LLM")
    ap.add_argument("--judge", action="store_true", help="grade answers with the automated LLM judge")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--repos", default=None, help="comma-separated subset of fixture repos")
    ap.add_argument("--name", default=None, help="run name (file stem for results/report)")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "sentence_transformers", "transformers"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    questions = load_questions(Path(args.dataset))
    if args.repos:
        keep = set(args.repos.split(","))
        questions = [q for q in questions if q["repo"] in keep]
    judge = None
    if args.judge:
        from evaluation.judge import Judge
        judge = Judge()

    results = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "dataset": os.path.relpath(args.dataset, EVAL_DIR.parent),
        "answers": args.answers, "judge": getattr(judge, "model", None),
        "runs": [],
        "failed_runs": [],
    }
    for c in args.configs.split(","):
        try:
            results["runs"].append(run_config(c.strip(), questions, args.answers, judge, args.limit))
        except Exception as exc:  # noqa: BLE001 - record the failure, keep evaluating the other configs
            logging.exception("config %s failed", c)
            results["failed_runs"].append({"config": c.strip(), "error": f"{type(exc).__name__}: {exc}"})
    name = args.name or "run_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    (EVAL_DIR / "results").mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "reports").mkdir(parents=True, exist_ok=True)
    out_json = EVAL_DIR / "results" / f"{name}.json"
    out_json.write_text(json.dumps(_clean(results), indent=2), encoding="utf-8")
    from evaluation.report import render_report
    out_md = EVAL_DIR / "reports" / f"{name}.md"
    out_md.write_text(render_report(_clean(results)), encoding="utf-8")
    print(f"\nWrote {out_json}\nWrote {out_md}")
    for run in results["runs"]:
        s = run["summary"]
        print(f"{run['config']:28s} R@5={s['recall@5']:.3f} MRR={s['mrr']:.3f} nDCG@5={s['ndcg@5']:.3f} ctxR={s['context_recall']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
