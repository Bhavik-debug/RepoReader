"""Repository structure graph built from parsed files (the source of truth for Architecture & Impact views).

Edge confidence levels (always reported to the user):
  - "static"        : resolved from an import statement / require() to a file in the repository.
  - "pattern"       : an HTTP client call whose literal URL matches a route pattern defined in the repo
                      (e.g. fetch(`/api/chats/${id}/query`) -> POST /api/chats/:sessionId/query).
  - "name-match"    : a file mentions a symbol's identifier (whole word) without a resolved import. Useful but
                      can be a false positive (same name, different thing) or miss dynamic usage.
Nothing here is produced by an LLM.
"""
from __future__ import annotations

import os
import posixpath
import re
from collections import defaultdict

from indexing.parsers import ParsedFile

JS_EXTS = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")


# ------------------------------------------------------------------------------ import resolution ----
def _resolve_js(spec: str, from_path: str, files: set[str]) -> str | None:
    if not spec.startswith("."):
        return None
    base = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), spec))
    cands = [base] + [base + e for e in JS_EXTS] + [posixpath.join(base, "index" + e) for e in JS_EXTS]
    return next((c for c in cands if c in files), None)


def _py_module_index(files: set[str]) -> dict[str, list[str]]:
    """dotted-suffix -> files. 'src/itsdangerous/signer.py' is reachable as 'itsdangerous.signer', 'signer', ..."""
    idx: dict[str, list[str]] = defaultdict(list)
    for f in files:
        if not f.endswith(".py"):
            continue
        mod = f[:-3]
        if mod.endswith("/__init__"):
            mod = mod[: -len("/__init__")]
        parts = mod.split("/")
        for i in range(len(parts)):
            idx[".".join(parts[i:])].append(f)
    return idx


def _resolve_py(spec: str, from_path: str, files: set[str], modidx: dict[str, list[str]]) -> str | None:
    if spec.startswith("."):
        level = len(spec) - len(spec.lstrip("."))
        rest = spec[level:]
        base = posixpath.dirname(from_path)
        for _ in range(level - 1):
            base = posixpath.dirname(base)
        target = posixpath.join(base, *rest.split(".")) if rest else base
        for c in (target + ".py", posixpath.join(target, "__init__.py")):
            if c in files:
                return c
        return None
    cands = modidx.get(spec, [])
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    # prefer the candidate closest to the importing file (same directory first)
    here = posixpath.dirname(from_path)
    return sorted(cands, key=lambda c: (posixpath.dirname(c) != here, len(c)))[0]


# ------------------------------------------------------------------------------------ API linking ----
def _route_regex(path: str) -> re.Pattern:
    parts = []
    for seg in path.strip("/").split("/"):
        if seg.startswith(":") or (seg.startswith("{") and seg.endswith("}")) or seg.startswith("<"):
            parts.append(r"[^/]+")
        else:
            parts.append(re.escape(seg))
    return re.compile(r"^/" + "/".join(parts) + r"/?$")


def _client_path(url: str) -> str:
    """'{}/chat/query' -> '/chat/query';  'http://x/api/a?b' -> '/api/a';  '/api/chats/{}' stays."""
    url = re.sub(r"^https?://[^/]+", "", url)
    url = url.split("?")[0].split("#")[0]
    url = re.sub(r"^\{\}", "", url)          # leading ${BASE_URL}
    if not url.startswith("/"):
        url = "/" + url
    return url.replace("{}", "__param__")


def _route_match(route_path: str, client_url: str) -> bool:
    cp = _client_path(client_url)
    if cp.count("__param__") and not re.search(r"[:{<]", route_path):
        return False
    return bool(_route_regex(route_path).match(cp.replace("__param__", "x")))


# ------------------------------------------------------------------------------------- the graph -----
def module_of(path: str) -> str:
    parts = path.split("/")
    if len(parts) == 1:
        return "(root)"
    if len(parts) >= 3 and parts[0] in ("src", "lib", "packages", "apps"):
        return "/".join(parts[:2])
    return parts[0]


def build_graph(parsed: dict[str, ParsedFile], package_json: dict | None = None) -> dict:
    files = set(parsed)
    modidx = _py_module_index(files)
    nodes, edges = [], []
    imported_by: dict[str, list[str]] = defaultdict(list)

    for path, pf in sorted(parsed.items()):
        resolved = []
        for spec in pf.imports:
            target = (_resolve_py(spec, path, files, modidx) if pf.language == "python"
                      else _resolve_js(spec, path, files) if pf.language in ("javascript", "typescript", "tsx") else None)
            if target and target != path and target not in resolved:
                resolved.append(target)
                edges.append({"source": path, "target": target, "kind": "import", "confidence": "static"})
                imported_by[target].append(path)
        nodes.append({
            "path": path, "module": module_of(path), "language": pf.language, "parser": pf.parser,
            "line_count": pf.line_count, "is_test": pf.is_test, "entry_point": pf.entry_point,
            "symbols": [{"name": s.name, "kind": s.kind, "start_line": s.start_line, "end_line": s.end_line,
                         "parent": s.parent} for s in pf.flat_symbols()][:200],
            "routes": pf.routes, "models": pf.models, "client_calls": pf.client_calls,
            "imports": pf.imports[:60], "resolved_imports": resolved,
        })

    # API edges: client call -> route definition
    routes = [(n["path"], r) for n in nodes for r in n["routes"]]
    for n in nodes:
        for call in n["client_calls"]:
            for rpath, r in routes:
                if rpath == n["path"]:
                    continue
                if (call["method"] == r["method"] or r["method"] == "ALL") and _route_match(r["path"], call["url"]):
                    edges.append({"source": n["path"], "target": rpath, "kind": "api", "confidence": "pattern",
                                  "detail": f"{call['method']} {call['url']} -> {r['method']} {r['path']}",
                                  "line": call["line"]})

    # entry points declared in package.json
    if package_json:
        main = package_json.get("main")
        for n in nodes:
            if main and n["path"].endswith(posixpath.normpath(main)) and not n["entry_point"]:
                n["entry_point"] = "package.json main"

    for n in nodes:
        n["imported_by"] = sorted(imported_by.get(n["path"], []))

    # module-level aggregation
    mods: dict[str, dict] = {}
    for n in nodes:
        m = mods.setdefault(n["module"], {"name": n["module"], "files": 0, "lines": 0, "languages": set(),
                                          "entry_points": [], "routes": 0, "models": 0, "tests": 0})
        m["files"] += 1
        m["lines"] += n["line_count"]
        m["languages"].add(n["language"])
        m["routes"] += len(n["routes"])
        m["models"] += len(n["models"])
        m["tests"] += int(n["is_test"])
        if n["entry_point"]:
            m["entry_points"].append(n["path"])
    node_mod = {n["path"]: n["module"] for n in nodes}
    medges: dict[tuple, dict] = {}
    for e in edges:
        a, b = node_mod[e["source"]], node_mod[e["target"]]
        if a == b:
            continue
        key = (a, b, e["kind"])
        me = medges.setdefault(key, {"source": a, "target": b, "kind": e["kind"], "weight": 0})
        me["weight"] += 1
    for m in mods.values():
        m["languages"] = sorted(m["languages"])

    return {
        "files": nodes,
        "edges": edges,
        "modules": sorted(mods.values(), key=lambda m: -m["lines"]),
        "module_edges": list(medges.values()),
        "stats": {
            "files": len(nodes), "edges": len(edges),
            "routes": sum(len(n["routes"]) for n in nodes), "models": sum(len(n["models"]) for n in nodes),
            "symbols": sum(len(n["symbols"]) for n in nodes), "tests": sum(1 for n in nodes if n["is_test"]),
            "parsed_files": sum(1 for n in nodes if n["parser"] != "none"),
        },
    }


# --------------------------------------------------------------------------------- impact analysis ---
_COMMON = {"get", "set", "run", "main", "init", "data", "value", "name", "type", "index", "test", "load", "save",
           "update", "create", "delete", "push", "pop", "call", "next", "error", "config", "app", "default"}

LIMITATIONS = [
    "Static analysis only: dynamic imports, dependency injection, reflection and string-built routes are not followed.",
    "Name-match relationships are found by whole-word identifier search and may include false positives "
    "(a different thing with the same name) or miss renamed/aliased usages.",
    "API links require a literal or template-string URL in the client code that matches a route pattern.",
    "Only files that were indexed are considered (generated, vendored and sensitive files are excluded).",
]


def _mentions(text: str, name: str) -> list[int]:
    if len(name) < 3:
        return []
    pat = re.compile(rf"(?<![A-Za-z0-9_$]){re.escape(name)}(?![A-Za-z0-9_$])")
    return [i for i, line in enumerate(text.splitlines(), 1) if pat.search(line)][:20]


def impact_analysis(graph: dict, read_source, target_kind: str, target: str, symbol_file: str | None = None) -> dict:
    """target_kind: file | symbol | route.  read_source(path) -> str (redacted source of an indexed file)."""
    by_path = {n["path"]: n for n in graph["files"]}
    result: dict = {"target": {"kind": target_kind, "value": target}, "definition": None,
                    "direct": [], "inferred": [], "routes": [], "models": [], "tests": [], "limitations": LIMITATIONS}

    def add(bucket: str, path: str, relationship: str, confidence: str, evidence: list | None = None) -> None:
        if any(x["path"] == path and x["relationship"] == relationship for x in result[bucket]):
            return
        result[bucket].append({"path": path, "relationship": relationship, "confidence": confidence,
                               "evidence_lines": evidence or [], "is_test": by_path.get(path, {}).get("is_test", False)})

    def dependents(path: str, depth: int = 2) -> None:
        frontier, seen = [path], {path}
        for level in range(1, depth + 1):
            nxt = []
            for p in frontier:
                for dep in by_path.get(p, {}).get("imported_by", []):
                    if dep in seen:
                        continue
                    seen.add(dep)
                    nxt.append(dep)
                    rel = "imports the target" if level == 1 else f"imports a dependent ({level} hops)"
                    add("direct" if level == 1 else "inferred", dep, rel, "static")
            frontier = nxt

    def api_consumers(file_path: str, routes: list[dict]) -> None:
        for r in routes:
            entry = {"method": r["method"], "path": r["path"], "file": file_path, "start_line": r["start_line"],
                     "end_line": r["end_line"], "consumers": []}
            for e in graph["edges"]:
                if e["kind"] == "api" and e["target"] == file_path and e["detail"].endswith(f"{r['method']} {r['path']}"):
                    entry["consumers"].append({"path": e["source"], "line": e.get("line"), "call": e["detail"]})
                    add("direct", e["source"], f"calls {r['method']} {r['path']}", "pattern", [e.get("line")])
            result["routes"].append(entry)

    if target_kind == "file":
        node = by_path.get(target)
        if not node:
            raise KeyError(target)
        result["definition"] = {"path": target, "symbols": len(node["symbols"]), "line_count": node["line_count"]}
        dependents(target)
        api_consumers(target, node["routes"])
        names = [m["name"] for m in node["models"]]
        result["models"] = node["models"]
        for sym in [s for s in node["symbols"] if not s["parent"]][:40] + [{"name": n} for n in names]:
            name = sym["name"]
            if name.lower() in _COMMON:
                continue
            for other in by_path:
                if other == target:
                    continue
                lines = _mentions(read_source(other), name)
                if lines:
                    static = target in by_path[other]["resolved_imports"]
                    add("direct" if static else "inferred", other, f"references `{name}`",
                        "static" if static else "name-match", lines[:5])
    elif target_kind == "symbol":
        defs = [(n["path"], s) for n in graph["files"] for s in n["symbols"] if s["name"] == target
                and (symbol_file is None or n["path"] == symbol_file)]
        if not defs:
            raise KeyError(target)
        def_path, sym = defs[0]
        result["definition"] = {"path": def_path, "symbol": sym, "other_definitions": [d[0] for d in defs[1:]]}
        for other in by_path:
            text = read_source(other)
            lines = _mentions(text, target)
            if other == def_path:
                lines = [ln for ln in lines if not (sym["start_line"] <= ln <= sym["end_line"])]
                if lines:
                    add("direct", other, f"uses `{target}` in the same file", "static", lines[:5])
                continue
            if lines:
                static = def_path in by_path[other]["resolved_imports"]
                add("direct" if static else "inferred", other,
                    f"references `{target}`" + (" and imports its file" if static else ""),
                    "static" if static else "name-match", lines[:5])
        node = by_path[def_path]
        # Importers of the defining file that never name the symbol may still reach it through the file's
        # exported API (e.g. tests calling the public function that calls this helper).
        for imp in node["imported_by"]:
            if not any(x["path"] == imp for x in result["direct"] + result["inferred"]):
                add("inferred", imp, f"imports `{def_path}` (may reach `{target}` indirectly)", "static")
        inside = [r for r in node["routes"] if sym["start_line"] <= r["start_line"] <= sym["end_line"]]
        api_consumers(def_path, inside)
        if target_kind == "symbol" and sym["kind"] in ("schema", "class"):
            result["models"] = [m for m in node["models"] if m["name"] in (target,)]
    elif target_kind == "route":
        method, _, rpath = target.partition(" ")
        hits = [(n["path"], r) for n in graph["files"] for r in n["routes"]
                if r["method"] == method.upper() and r["path"] == rpath]
        if not hits:
            raise KeyError(target)
        def_path, r = hits[0]
        result["definition"] = {"path": def_path, "route": r}
        api_consumers(def_path, [r])
        # models referenced inside the handler body
        body = "\n".join(read_source(def_path).splitlines()[r["start_line"] - 1:r["end_line"]])
        all_models = [(n["path"], m) for n in graph["files"] for m in n["models"]]
        for mpath, m in all_models:
            if _mentions(body, m["name"]):
                result["models"].append({**m, "path": mpath})
                add("direct", mpath, f"model `{m['name']}` used by the handler", "name-match")
    else:
        raise ValueError("target_kind must be file, symbol or route")

    # tests: anything in the impact set (or referencing the target) that is a test file
    touched = {x["path"] for b in ("direct", "inferred") for x in result[b]}
    for p in sorted(touched):
        if by_path.get(p, {}).get("is_test"):
            result["tests"].append(p)
    result["summary"] = {
        "direct": len(result["direct"]), "inferred": len(result["inferred"]), "routes": len(result["routes"]),
        "tests": len(result["tests"]),
    }
    return result


def read_package_json(root: str) -> dict | None:
    import json
    p = os.path.join(root, "package.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None
