"""Render an evaluation results dict as a human-readable Markdown report."""
from __future__ import annotations


def _f(v, pct: bool = False) -> str:
    if v is None:
        return "–"
    return f"{v * 100:.1f}%" if pct else f"{v:.3f}"


def render_report(results: dict) -> str:
    runs = results["runs"]
    lines = [
        f"# RepoReader RAG evaluation — {results['generated_at']}",
        "",
        f"Dataset: `{results['dataset']}` · answers generated: **{results['answers']}** · "
        f"judge: **{results['judge'] or 'none'}**",
        "",
        "File-level relevance: a chunk ranking is collapsed to the ordered list of unique files. "
        "`ctx recall` = share of expected files present in the chunks actually placed in the LLM prompt. "
        "`symbol cov` = share of expected identifiers present in that context.",
        "",
        *(["**Failed configs:** " + "; ".join(f"`{f['config']}` ({f['error']})" for f in results.get("failed_runs", [])), ""]
          if results.get("failed_runs") else []),
        "## Retrieval summary (answerable questions)",
        "",
        "| config | R@1 | R@3 | R@5 | P@3 | MRR | nDCG@5 | ctx recall | symbol cov | ctx chars | retrieve s/q | degraded q |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        s = r["summary"]
        lines.append(f"| `{r['config']}` | {_f(s['recall@1'])} | {_f(s['recall@3'])} | {_f(s['recall@5'])} | "
                     f"{_f(s['precision@3'])} | {_f(s['mrr'])} | {_f(s['ndcg@5'])} | {_f(s['context_recall'])} | "
                     f"{_f(s['symbol_coverage'])} | {round(s.get('context_chars_mean') or 0)} | {r['timings'].get('retrieve_mean_s')} | {s.get('degraded_queries', '–')} |")

    repos = sorted({k for r in runs for k in r["summary"].get("by_repo", {})})
    if repos:
        lines += ["", "## MRR / context recall by repository", "",
                  "`reporeader` and `cors` were inspected while developing; `itsdangerous` and `flask` were not used for "
                  "any design decision and act as held-out repositories.", "",
                  "| config | " + " | ".join(f"{k} (n={runs[0]['summary']['by_repo'].get(k, {}).get('n', '?')})" for k in repos) + " |",
                  "|---|" + "---|" * len(repos)]
        for r in runs:
            br = r["summary"].get("by_repo", {})
            lines.append(f"| `{r['config']}` | " + " | ".join(
                f"{_f(br[k]['mrr'])} / {_f(br[k]['context_recall'])}" if k in br else "–" for k in repos) + " |")

    mixed = [r for r in runs if len(r["summary"].get("reranker_used") or {}) > 1]
    if mixed:
        lines += ["", "**Reranker actually used per query** (NVIDIA falls back to the local cross-encoder when the hosted "
                  "endpoint rejects the request):", ""]
        lines += [f"- `{r['config']}`: " + ", ".join(f"{k}: {v}" for k, v in r["summary"]["reranker_used"].items()) for r in mixed]
    cats = sorted({c for r in runs for c in r["summary"]["by_category"]})
    lines += ["", "## Recall@5 / context recall by category", "",
              "| category | n | " + " | ".join(f"`{r['config']}`" for r in runs) + " |",
              "|---|---|" + "---|" * len(runs)]
    for c in cats:
        n = next(r["summary"]["by_category"][c]["n"] for r in runs if c in r["summary"]["by_category"])
        cells = []
        for r in runs:
            v = r["summary"]["by_category"].get(c)
            cells.append(f"{_f(v['recall@5'])} / {_f(v['context_recall'])}" if v else "–")
        lines.append(f"| {c} | {n} | " + " | ".join(cells) + " |")

    if any("answers" in r["summary"] for r in runs):
        lines += ["", "## Answer quality", "",
                  "| config | answers | with citations | citation valid | citation grounded | citation correct file | "
                  "faithfulness* | unsupported claims* | correct abstention | false abstention |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for r in runs:
            a = r["summary"].get("answers")
            if not a:
                continue
            j = a.get("judge", {})
            lines.append(f"| `{r['config']}` | {a['n']} | {_f(a['answers_with_citations'], True)} | "
                         f"{_f(a['citation_valid_rate'], True)} | {_f(a['citation_grounded_rate'], True)} | "
                         f"{_f(a['citation_correct_rate'], True)} | {_f(j.get('faithfulness_mean'), True)} | "
                         f"{_f(j.get('unsupported_claim_rate'), True)} | {_f(a['correct_abstention_rate'], True)} | "
                         f"{_f(a['false_abstention_rate'], True)} |")
        lines += ["", "\\* AUTOMATED LLM JUDGE, not human ground truth. Citation columns are computed "
                  "deterministically against the fixture files (valid = file exists and line range is inside it; "
                  "grounded = overlaps a chunk that was actually in the prompt; correct file = expected/related file)."]

    lines += ["", "## Per-question failure analysis", "",
              "Questions where the expected files were not all in the LLM context, per config.", ""]
    for r in runs:
        fails = [q for q in r["questions"] if q["answerable"] and (q["retrieval"].get("context_recall") or 0) < 1]
        lines.append(f"### `{r['config']}` — {len(fails)} incomplete-context questions")
        lines.append("")
        if not fails:
            lines.append("None.")
        for q in fails:
            missing = sorted(set(q["expected_files"]) - set(q["retrieval"]["context_files"]))
            lines.append(f"- **{q['id']}** ({q['category']}) _{q['question']}_ — missing: "
                         f"{', '.join(f'`{m}`' for m in missing)}; context: "
                         f"{', '.join(f'`{c}`' for c in q['retrieval']['context_files']) or '—'}")
        lines.append("")

    if len(runs) >= 2:
        base, best = runs[0], runs[-1]
        lines += [f"## Per-question delta: `{best['config']}` vs `{base['config']}` (context recall)", ""]
        bq = {q["id"]: q for q in base["questions"]}
        improved, regressed = [], []
        for q in best["questions"]:
            if not q["answerable"] or q["id"] not in bq:
                continue
            d = (q["retrieval"]["context_recall"] or 0) - (bq[q["id"]]["retrieval"]["context_recall"] or 0)
            if d > 0:
                improved.append((q["id"], d))
            elif d < 0:
                regressed.append((q["id"], d))
        lines.append(f"- Improved ({len(improved)}): " + (", ".join(f"{i} (+{d:.2f})" for i, d in improved) or "none"))
        lines.append(f"- Regressed ({len(regressed)}): " + (", ".join(f"{i} ({d:.2f})" for i, d in regressed) or "none"))
        lines.append("")
    return "\n".join(lines) + "\n"
