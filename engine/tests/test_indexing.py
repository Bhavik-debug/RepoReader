"""Parsing, chunking, filtering, redaction and incremental indexing."""
import uuid

from conftest import FakeEmbedder
from indexing.chunker import chunk_parsed_file
from indexing.file_filter import exclusion_reason, looks_minified
from indexing.parsers import parse_file
from indexing.pipeline import index_repository
from indexing.redact import redact
from vector_db import collection_name

# ------------------------------------------------------------------------------------- parsers ------


def test_python_parser_extracts_symbols_routes_models_imports():
    src = '''import os
from .signer import Signer
from pydantic import BaseModel

class Item(BaseModel):
    name: str

class Service:
    @staticmethod
    def run(x):
        return helper(x)

@app.post("/items")
async def create_item(item: Item):
    return Service.run(item)

if __name__ == "__main__":
    main()
'''
    pf = parse_file("pkg/app.py", src)
    assert pf.parser == "python-ast"
    names = {(s.name, s.kind) for s in pf.flat_symbols()}
    assert {("Item", "class"), ("Service", "class"), ("run", "method"), ("create_item", "function")} <= names
    run = next(s for s in pf.flat_symbols() if s.name == "run")
    assert run.parent == "Service" and run.start_line == 9  # decorator line included
    assert "helper" in run.calls
    assert pf.routes == [{"method": "POST", "path": "/items", "handler": "create_item", "start_line": 13,
                          "end_line": 15, "framework": "fastapi/flask"}]
    assert pf.models[0]["name"] == "Item" and pf.models[0]["kind"] == "pydantic"
    assert ".signer" in pf.imports and "os" in pf.imports
    assert pf.entry_point == "__main__ guard"


def test_python_syntax_error_falls_back_without_crashing():
    pf = parse_file("bad.py", "def broken(:\n  pass\n")
    assert pf.parser == "none" and pf.error
    chunks = chunk_parsed_file("r", pf, "def broken(:\n  pass\n")
    assert chunks and chunks[0].symbol_type == "block"


def test_js_parser_routes_models_client_calls_and_nested_handlers(sample_repo):
    server = parse_file("backend/server.js", (sample_repo / "backend/server.js").read_text())
    assert server.parser == "tree-sitter-javascript"
    assert [(r["method"], r["path"]) for r in server.routes] == [("POST", "/api/login"), ("GET", "/api/items/:id")]
    assert "./models/User" in server.imports
    assert server.entry_point == "app.listen"
    assert any(s.name == "requireAuth" for s in server.symbols)

    user = parse_file("backend/models/User.js", (sample_repo / "backend/models/User.js").read_text())
    assert {m["name"] for m in user.models} == {"UserSchema", "User"}
    assert any(s.name == "validatePassword" for s in user.symbols)

    api = parse_file("frontend/src/api.js", (sample_repo / "frontend/src/api.js").read_text())
    calls = {(c["method"], c["url"]) for c in api.client_calls}
    assert calls == {("POST", "/api/login"), ("GET", "/api/items/{}")}

    comp = parse_file("src/App.jsx", "function App() {\n  const onClick = () => {\n    go();\n  };\n  return <div onClick={onClick} />;\n}\n")
    app = comp.symbols[0]
    assert app.kind == "component" and [c.name for c in app.children] == ["onClick"]


def test_typescript_interfaces_and_classes():
    src = "export interface User { id: string }\nexport class Repo {\n  find(id: string): User { return db.get(id); }\n}\n"
    pf = parse_file("src/repo.ts", src)
    assert pf.parser == "tree-sitter-typescript"
    kinds = {(s.name, s.kind) for s in pf.flat_symbols()}
    assert ("User", "interface") in kinds and ("Repo", "class") in kinds and ("find", "method") in kinds


# ------------------------------------------------------------------------------------- chunker ------


def _check_invariants(text, chunks, max_chars=2400):
    lines = text.splitlines(keepends=True)
    covered = set()
    for c in chunks:
        assert c.content == "".join(lines[c.start_line - 1:c.end_line])
        covered.update(range(c.start_line, c.end_line + 1))
    for i, line in enumerate(lines, 1):
        if line.strip():
            assert i in covered, f"line {i} not covered"
    assert max(len(c.content) for c in chunks) <= max_chars * 1.2


def test_chunker_follows_structure_and_covers_every_line():
    funcs = "\n\n".join(f"def func_{i}(a, b):\n    '''doc {i}'''\n" + "    x = a + b\n" * 40 + "    return x" for i in range(6))
    text = "import os\n\nCONST = 1\n\n" + funcs + "\n"
    pf = parse_file("m.py", text)
    chunks = chunk_parsed_file("repo", pf, text)
    _check_invariants(text, chunks)
    named = [c.symbol_name for c in chunks if c.symbol_type == "function"]
    assert named == [f"func_{i}" for i in range(6)]


def test_large_class_is_split_into_methods_with_parent():
    methods = "\n".join(f"    def m{i}(self):\n" + "        v = 1\n" * 60 + "        return v\n" for i in range(4))
    text = f"class Big:\n    attr = 1\n\n{methods}"
    pf = parse_file("big.py", text)
    chunks = chunk_parsed_file("repo", pf, text)
    _check_invariants(text, chunks)
    meth = [c for c in chunks if c.symbol_type == "method"]
    assert [c.symbol_name for c in meth] == ["m0", "m1", "m2", "m3"]
    assert all(c.parent_symbol == "Big" for c in meth)


def test_window_fallback_for_unparsed_language_and_deterministic_ids():
    text = "".join(f"line {i} of a go file with some words\n" for i in range(200))
    pf = parse_file("main.go", text)
    assert pf.parser == "none"
    c1 = chunk_parsed_file("repo", pf, text)
    c2 = chunk_parsed_file("repo", pf, text)
    _check_invariants(text, c1)
    assert [c.id for c in c1] == [c.id for c in c2]
    assert all(uuid.UUID(c.id) for c in c1)
    assert len({c.id for c in c1}) == len(c1)


# -------------------------------------------------------------------------------- filter/redact ---


def test_file_filter_excludes_sensitive_generated_and_dependency_files(sample_repo):
    assert exclusion_reason(".env") == "sensitive"
    assert exclusion_reason("config/.env.production") == "sensitive"
    assert exclusion_reason("keys/id_rsa") == "sensitive"
    assert exclusion_reason("config/deploy.pem") == "sensitive"
    assert exclusion_reason("secrets.yaml") == "sensitive"
    assert exclusion_reason("node_modules/x/index.js") == "excluded_dir"
    assert exclusion_reason("dist/app.min.js") == "excluded_dir"
    assert exclusion_reason("static/app.min.js") == "generated"
    assert exclusion_reason("package-lock.json") == "metadata"
    assert exclusion_reason("assets/logo.bin", str(sample_repo / "assets/logo.bin")) == "binary_or_media"
    assert exclusion_reason("src/app.py") is None
    assert looks_minified("x" * 6000)


def test_redaction_masks_secrets_and_preserves_line_numbers():
    text = (
        'API_KEY = "nvapi-abcdefghijklmnopqrstuvwxyz0123"\n'
        "aws = 'AKIAABCDEFGHIJKLMNOP'\n"
        "-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEA\nlinetwo\n-----END RSA PRIVATE KEY-----\n"
        "db = 'postgres://admin:hunter2secret@db:5432/x'\n"
        'password = "s3cr3t-value"\n'
        'token = "ghp_' + "a" * 36 + '"\n'
        'example_password = "changeme"\n'
        "safe = compute(password)\n"
    )
    r = redact(text)
    assert r.text.count("\n") == text.count("\n")
    for secret in ("nvapi-abcdef", "AKIAABCDEFGHIJKLMNOP", "MIIEpAIBAAKCAQEA", "hunter2secret", "s3cr3t-value", "ghp_aaaa"):
        assert secret not in r.text
    assert "postgres://admin:[REDACTED:url_credentials]@db" in r.text
    assert 'example_password = "changeme"' in r.text  # placeholder kept
    assert "safe = compute(password)" in r.text       # code reference kept
    assert r.total >= 6


# --------------------------------------------------------------------------- pipeline (integration) --


def test_index_repository_end_to_end(sample_repo, store, vstore, embedder):
    stats = index_repository("repo1", sample_repo, embedder=embedder, vstore=vstore, store=store, mode="full")
    manifest = store.load_manifest("repo1")
    files = set(manifest["files"])
    assert ".env" not in files and "config/deploy.pem" not in files and "README.md" not in files
    assert not any(f.startswith("node_modules/") for f in files)
    assert "assets/logo.bin" not in files
    assert {"backend/server.js", "engine/payments.py", "frontend/src/api.js"} <= files
    assert stats.skipped["sensitive"] == 2
    # secrets in ordinary files are redacted everywhere they are stored
    for c in store.load_chunks("repo1"):
        assert "sk_live_51Hx" not in c["raw_code_content"] and "hunter2secret" not in c["raw_code_content"]
    assert "sk_live" not in store.read_source("repo1", "engine/payments.py")
    assert stats.redactions >= 2
    # vectors == catalog, no duplicates
    assert vstore.count(manifest["collection"]) == len(store.load_chunks("repo1")) == stats.chunks_total
    graph = store.load_graph("repo1")
    assert graph["stats"]["routes"] == 2


def test_incremental_reindex_only_touches_changed_files(sample_repo, store, vstore, embedder):
    index_repository("repo1", sample_repo, embedder=embedder, vstore=vstore, store=store)
    first = store.load_manifest("repo1")
    coll = first["collection"]

    (sample_repo / "engine/ledger.py").write_text("def record_entry(payment_id, amount, currency='EUR'):\n    return 1\n")
    (sample_repo / "engine/fx.py").write_text("def convert(amount, rate):\n    return amount * rate\n")
    (sample_repo / "frontend/src/api.js").unlink()
    embedder.passages_embedded = 0

    stats = index_repository("repo1", sample_repo, embedder=embedder, vstore=vstore, store=store)
    assert stats.mode == "incremental"
    assert (stats.files_added, stats.files_changed, stats.files_removed) == (1, 1, 1)
    chunks = store.load_chunks("repo1")
    touched = [c for c in chunks if c["file_path"] in ("engine/ledger.py", "engine/fx.py")]
    assert embedder.passages_embedded == len(touched)               # nothing else re-embedded
    assert not any(c["file_path"] == "frontend/src/api.js" for c in chunks)
    assert vstore.count(coll) == len(chunks)                          # no stale or duplicate vectors
    assert "currency" in store.read_source("repo1", "engine/ledger.py")
    # unchanged repo -> nothing embedded at all
    embedder.passages_embedded = 0
    again = index_repository("repo1", sample_repo, embedder=embedder, vstore=vstore, store=store)
    assert again.files_unchanged == again.files_indexed and embedder.passages_embedded == 0


def test_embedding_model_change_rebuilds_into_new_collection(sample_repo, store, vstore, embedder):
    index_repository("repo1", sample_repo, embedder=embedder, vstore=vstore, store=store)
    old = store.load_manifest("repo1")["collection"]
    other = FakeEmbedder(dim=64, model_id="other-model")
    stats = index_repository("repo1", sample_repo, embedder=other, vstore=vstore, store=store)
    new = store.load_manifest("repo1")["collection"]
    assert stats.mode == "full" and new != old
    assert new == collection_name("repo1", other.version)
    assert not vstore.exists(old)  # vectors from different models are never mixed
    assert vstore.count(new) == stats.chunks_total


def test_iife_module_pattern_exposes_inner_functions():
    src = "(function () {\n  'use strict';\n  function isOriginAllowed(origin, allowed) {\n    return origin === allowed;\n  }\n  function cors(o) {\n    return isOriginAllowed(o, 1);\n  }\n  module.exports = cors;\n}());\n"
    pf = parse_file("lib/index.js", src)
    assert [s.name for s in pf.symbols] == ["isOriginAllowed", "cors"]
    chunks = chunk_parsed_file("r", pf, src)
    _check_invariants(src, chunks)
    assert any("isOriginAllowed" in c.symbols for c in chunks)


def test_changelogs_are_excluded():
    for name in ("HISTORY.md", "CHANGES.rst", "docs/changelog.md"):
        assert exclusion_reason(name) == "metadata"


def test_chunks_rejected_by_embedder_stay_lexically_searchable(sample_repo, store, vstore, settings):
    from retrieval.retriever import HybridRetriever

    class Picky(FakeEmbedder):
        def embed_passages(self, texts):
            return [None if "record_entry" in t else v for t, v in zip(texts, super().embed_passages(texts), strict=True)]
    emb = Picky()
    stats = index_repository("repo1", sample_repo, embedder=emb, vstore=vstore, store=store)
    assert stats.chunks_without_vector >= 1
    coll = store.load_manifest("repo1")["collection"]
    assert vstore.count(coll) == stats.chunks_total - stats.chunks_without_vector
    res = HybridRetriever(settings, store, vstore, emb, None).retrieve("repo1", "where is record_entry defined?")
    assert res.context[0]["file_path"] == "engine/ledger.py"
