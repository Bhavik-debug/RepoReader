"""Language-aware parsing of source files into symbols and structural facts.

Supported with a real parser (tested):
  - Python            -> stdlib `ast`
  - JavaScript / JSX  -> tree-sitter (tree_sitter_javascript)
  - TypeScript / TSX  -> tree-sitter (tree_sitter_typescript)
Everything else gets language detection only (parser="none") and is chunked with the line-window fallback.

Extracted facts: symbols (functions, classes, methods, components, nested named functions) with exact line
ranges, file-level imports, names called inside each symbol, HTTP routes (Express-style `app.get('/x')`,
FastAPI/Flask decorators), DB models (Mongoose models/schemas, Pydantic/ORM classes), outgoing HTTP client
calls (fetch/axios/requests/httpx with literal URLs) and entry-point markers. These are *static* facts:
dynamic dispatch, computed routes and reflection are not resolved.
"""
from __future__ import annotations

import ast
import logging
import os
import re
from dataclasses import asdict, dataclass, field

logger = logging.getLogger("RepoReader.parsers")

EXT_LANGUAGE = {
    ".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "tsx", ".mts": "typescript", ".cts": "typescript",
    ".go": "go", ".java": "java", ".kt": "kotlin", ".rb": "ruby", ".rs": "rust", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".hpp": "cpp", ".cs": "csharp", ".php": "php", ".swift": "swift",
    ".scala": "scala", ".sh": "shell", ".bash": "shell", ".ps1": "powershell", ".sql": "sql",
    ".html": "html", ".css": "css", ".scss": "scss", ".vue": "vue", ".svelte": "svelte",
    ".md": "markdown", ".rst": "rst", ".txt": "text", ".json": "json", ".yml": "yaml", ".yaml": "yaml",
    ".toml": "toml", ".ini": "ini", ".cfg": "ini", ".xml": "xml", ".graphql": "graphql", ".proto": "protobuf",
}
SPECIAL_NAMES = {"dockerfile": "dockerfile", "makefile": "makefile", "procfile": "text"}

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "options", "head", "all"}
TEST_PATH_RE = re.compile(r"(^|/)(tests?|__tests__|spec)(/|$)|(^|/)test_[^/]+\.py$|_test\.(py|go)$|\.(test|spec)\.[jt]sx?$")


def detect_language(path: str) -> str:
    name = os.path.basename(path).lower()
    if name in SPECIAL_NAMES:
        return SPECIAL_NAMES[name]
    return EXT_LANGUAGE.get(os.path.splitext(name)[1], "text")


def is_test_path(path: str) -> bool:
    return bool(TEST_PATH_RE.search(path.replace("\\", "/").lower()))


@dataclass
class Symbol:
    name: str
    kind: str
    start_line: int
    end_line: int
    parent: str | None = None
    calls: list[str] = field(default_factory=list)
    children: list[Symbol] = field(default_factory=list)

    @property
    def qualified(self) -> str:
        return f"{self.parent}.{self.name}" if self.parent else self.name


@dataclass
class ParsedFile:
    path: str
    language: str
    line_count: int
    parser: str = "none"
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[str] = field(default_factory=list)
    routes: list[dict] = field(default_factory=list)
    models: list[dict] = field(default_factory=list)
    client_calls: list[dict] = field(default_factory=list)
    entry_point: str | None = None
    is_test: bool = False
    error: str | None = None

    def flat_symbols(self) -> list[Symbol]:
        out: list[Symbol] = []

        def walk(s: Symbol) -> None:
            out.append(s)
            for c in s.children:
                walk(c)
        for s in self.symbols:
            walk(s)
        return out

    def to_dict(self) -> dict:
        d = asdict(self)
        d["symbols"] = [_sym_dict(s) for s in self.symbols]
        return d


def _sym_dict(s: Symbol) -> dict:
    return {"name": s.name, "kind": s.kind, "start_line": s.start_line, "end_line": s.end_line, "parent": s.parent,
            "calls": s.calls[:60], "children": [_sym_dict(c) for c in s.children]}


def symbol_from_dict(d: dict) -> Symbol:
    return Symbol(d["name"], d["kind"], d["start_line"], d["end_line"], d.get("parent"), d.get("calls", []),
                  [symbol_from_dict(c) for c in d.get("children", [])])


def parsed_from_dict(d: dict) -> ParsedFile:
    pf = ParsedFile(**{k: v for k, v in d.items() if k != "symbols"})
    pf.symbols = [symbol_from_dict(s) for s in d.get("symbols", [])]
    return pf


def _dedupe(seq):
    seen = set()
    out = []
    for x in seq:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


# ============================================================================ Python ===
_PY_MODEL_BASES = {"BaseModel": "pydantic", "SQLModel": "sqlmodel", "Model": "orm", "Base": "orm",
                   "Document": "odm", "DeclarativeBase": "orm", "Schema": "schema"}


def _py_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _py_str(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):  # f"{BASE}/index-repo" -> "{}/index-repo"
        return "".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{}" for v in node.values)
    return None


def _py_calls(node: ast.AST) -> list[str]:
    return _dedupe(_py_name(n.func) for n in ast.walk(node) if isinstance(n, ast.Call))


def _py_start(node) -> int:
    decos = getattr(node, "decorator_list", None) or []
    return min([d.lineno for d in decos] + [node.lineno])


def parse_python(path: str, text: str) -> ParsedFile:
    pf = ParsedFile(path, "python", text.count("\n") + 1, parser="python-ast", is_test=is_test_path(path))
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError) as exc:
        pf.parser, pf.error = "none", f"SyntaxError: {exc}"
        return pf

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            pf.imports.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            dots = "." * (node.level or 0)
            if node.module:
                pf.imports.append(dots + node.module)
            else:
                pf.imports.extend(dots + a.name for a in node.names)
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Attribute) and fn.attr in HTTP_METHODS | {"request", "stream"} and node.args:
                owner = _py_name(fn.value)
                url = _py_str(node.args[0])
                if owner in {"requests", "httpx", "client", "session", "http"} and url and ("/" in url or "{" in url):
                    pf.client_calls.append({"method": fn.attr.upper(), "url": url, "line": node.lineno})
    pf.imports = _dedupe(pf.imports)

    def visit_def(node, parent: str | None) -> Symbol:
        kind = "class" if isinstance(node, ast.ClassDef) else ("method" if parent else "function")
        sym = Symbol(node.name, kind, _py_start(node), node.end_lineno or node.lineno, parent, _py_calls(node))
        if isinstance(node, ast.ClassDef):
            for b in node.bases:
                bname = _py_name(b)
                if bname in _PY_MODEL_BASES:
                    pf.models.append({"name": node.name, "kind": _PY_MODEL_BASES[bname], "start_line": sym.start_line,
                                      "end_line": sym.end_line})
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    sym.children.append(visit_def(child, node.name))
        for deco in getattr(node, "decorator_list", []):
            if isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute):
                attr = deco.func.attr
                route_path = _py_str(deco.args[0]) if deco.args else None
                if attr in HTTP_METHODS | {"route", "api_route", "websocket"} and route_path and route_path.startswith("/"):
                    methods = [attr.upper()] if attr in HTTP_METHODS else ["GET"]
                    for kw in deco.keywords:
                        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                            methods = [_py_str(e).upper() for e in kw.value.elts if _py_str(e)] or methods
                    for m in methods:
                        pf.routes.append({"method": m, "path": route_path, "handler": node.name,
                                          "start_line": sym.start_line, "end_line": sym.end_line,
                                          "framework": "fastapi/flask"})
        return sym

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            pf.symbols.append(visit_def(node, None))
        elif isinstance(node, ast.If):
            t = node.test
            if (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name) and t.left.id == "__name__"
                    and any(_py_str(c) == "__main__" for c in t.comparators)):
                pf.entry_point = "__main__ guard"
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            ctor = _py_name(node.value.func)
            if ctor in {"FastAPI", "Flask", "APIRouter", "Blueprint"} and not pf.entry_point:
                pf.entry_point = f"{ctor} application"
    return pf


# ======================================================================= JS / TS ======
_TS_LANGS: dict[str, object] = {}


def _ts_language(lang: str):
    if lang not in _TS_LANGS:
        from tree_sitter import Language
        if lang == "javascript":
            import tree_sitter_javascript as m
            _TS_LANGS[lang] = Language(m.language())
        else:
            import tree_sitter_typescript as m
            _TS_LANGS[lang] = Language(m.language_tsx() if lang == "tsx" else m.language_typescript())
    return _TS_LANGS[lang]


def _txt(node) -> str:
    return node.text.decode("utf-8", errors="replace") if node is not None else ""


def _lines(node) -> tuple[int, int]:
    s, e = node.start_point, node.end_point
    end = e.row + 1
    if e.column == 0 and e.row > s.row:
        end -= 1
    return s.row + 1, end


_FUNC_TYPES = {"arrow_function", "function_expression", "function", "generator_function"}
_DECL_FUNC_TYPES = {"function_declaration", "generator_function_declaration"}
_CLASS_TYPES = {"class_declaration", "abstract_class_declaration", "class"}
_TS_TYPE_DECLS = {"interface_declaration": "interface", "type_alias_declaration": "type", "enum_declaration": "enum"}
_ROUTER_OBJECTS = re.compile(r"^(app|router|server|api|route|r|express|fastify|[a-z]+Router)$")


def _string_value(node) -> str | None:
    if node is None:
        return None
    if node.type == "string":
        return _txt(node)[1:-1]
    if node.type == "template_string":
        out = []
        for ch in node.children:
            if ch.type == "template_substitution":
                out.append("{}")
            elif ch.type in ("string_fragment",):
                out.append(_txt(ch))
        if not out:  # older grammars expose raw text only
            return re.sub(r"\$\{[^}]*\}", "{}", _txt(node)[1:-1])
        return "".join(out)
    return None


def _first_arg(call):
    args = call.child_by_field_name("arguments")
    if args is None:
        return None, []
    named = [a for a in args.named_children if a.type != "comment"]
    return (named[0] if named else None), named


def _callee_name(call) -> str | None:
    fn = call.child_by_field_name("function")
    if fn is None:
        return None
    if fn.type == "identifier":
        return _txt(fn)
    if fn.type == "member_expression":
        return _txt(fn.child_by_field_name("property"))
    return None


def _calls_in(node) -> list[str]:
    out = []
    stack = [node]
    while stack:
        n = stack.pop()
        if n.type in ("call_expression", "new_expression"):
            name = _callee_name(n) if n.type == "call_expression" else _txt(n.child_by_field_name("constructor"))
            if name:
                out.append(name)
        stack.extend(n.children)
    return _dedupe(reversed(out))


def _iife_body(expr):
    """Body block of an immediately-invoked function expression, or None."""
    while expr is not None and expr.type in ("parenthesized_expression", "unary_expression") and expr.named_children:
        expr = expr.named_children[-1]  # (function(){}()) and !function(){}()
    if expr is None or expr.type != "call_expression":
        return None
    fn = expr.child_by_field_name("function")
    while fn is not None and fn.type == "parenthesized_expression" and fn.named_children:
        fn = fn.named_children[0]
    if fn is None or fn.type not in ("function_expression", "function", "arrow_function"):
        return None
    body = fn.child_by_field_name("body")
    return body if body is not None and body.type == "statement_block" else None


def _contains_jsx(node) -> bool:
    stack = [node]
    while stack:
        n = stack.pop()
        if n.type in ("jsx_element", "jsx_self_closing_element", "jsx_fragment"):
            return True
        stack.extend(n.children)
    return False


def parse_js_like(path: str, text: str, language: str) -> ParsedFile:
    pf = ParsedFile(path, language, text.count("\n") + 1, is_test=is_test_path(path))
    try:
        from tree_sitter import Parser
        parser = Parser(_ts_language(language))
        tree = parser.parse(text.encode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        pf.error = f"tree-sitter unavailable: {type(exc).__name__}"
        return pf
    pf.parser = f"tree-sitter-{language}"
    root = tree.root_node
    if root.has_error:
        pf.error = "partial parse (syntax errors present)"

    def func_symbol(name: str, node, parent: str | None, kind_hint: str | None = None) -> Symbol:
        s, e = _lines(node)
        kind = kind_hint or ("method" if parent else "function")
        if kind == "function" and name[:1].isupper() and _contains_jsx(node):
            kind = "component"
        sym = Symbol(name, kind, s, e, parent, _calls_in(node))
        # nested named functions (e.g. handlers inside a React component) become children
        body = node.child_by_field_name("body") or node.child_by_field_name("value")
        if body is not None:
            for child in body.named_children if body.type in ("statement_block", "class_body") else []:
                for n2, v2, kind2 in _named_defs(child):
                    sym.children.append(func_symbol(n2, v2, name, kind2))
        return sym

    def _named_defs(node):
        """Yield (name, node_for_range, kind) for definitions directly represented by `node`."""
        t = node.type
        if t == "export_statement":
            decl = node.child_by_field_name("declaration")
            if decl is not None:
                for name, _n, k in _named_defs(decl):
                    yield name, node, k  # include the `export` keyword in the range
            else:
                val = node.child_by_field_name("value")
                if val is not None and val.type in _FUNC_TYPES | _DECL_FUNC_TYPES | _CLASS_TYPES:
                    yield "default", node, "function"
            return
        if t in _DECL_FUNC_TYPES:
            yield _txt(node.child_by_field_name("name")), node, None
        elif t in _CLASS_TYPES and node.child_by_field_name("name") is not None:
            yield _txt(node.child_by_field_name("name")), node, "class"
        elif t in _TS_TYPE_DECLS:
            yield _txt(node.child_by_field_name("name")), node, _TS_TYPE_DECLS[t]
        elif t in ("lexical_declaration", "variable_declaration"):
            for decl in node.named_children:
                if decl.type != "variable_declarator":
                    continue
                val = decl.child_by_field_name("value")
                name = _txt(decl.child_by_field_name("name"))
                if val is not None and val.type in _FUNC_TYPES:
                    yield name, node, None
                elif val is not None and val.type in _CLASS_TYPES:
                    yield name, node, "class"
                elif val is not None and val.type == "new_expression" and re.search(r"Schema$", _txt(val.child_by_field_name("constructor"))):
                    yield name, node, "schema"
        elif t == "method_definition":
            yield _txt(node.child_by_field_name("name")), node, "method"
        elif t in ("field_definition", "public_field_definition"):
            val = node.child_by_field_name("value")
            prop = node.child_by_field_name("property") or node.child_by_field_name("name")
            if val is not None and val.type in _FUNC_TYPES and prop is not None:
                yield _txt(prop), node, "method"
        elif t == "expression_statement":
            expr = node.named_children[0] if node.named_children else None
            iife = _iife_body(expr)
            if iife is not None:
                # (function () { ... })() module pattern: its inner definitions are the real top level
                for inner in iife.named_children:
                    yield from _named_defs(inner)
                return
            if expr is not None and expr.type == "assignment_expression":
                left, right = expr.child_by_field_name("left"), expr.child_by_field_name("right")
                if right is not None and right.type in _FUNC_TYPES and left is not None and left.type == "member_expression":
                    # UserSchema.methods.setPassword = function () {...}  /  module.exports.foo = ...
                    yield _txt(left.child_by_field_name("property")), node, "function"

    def class_symbol(name: str, node, parent: str | None) -> Symbol:
        s, e = _lines(node)
        sym = Symbol(name, "class", s, e, parent, _calls_in(node))
        cls = node
        if node.type == "export_statement":
            cls = node.child_by_field_name("declaration") or node
        if cls.type in ("lexical_declaration", "variable_declaration"):
            for d in cls.named_children:
                v = d.child_by_field_name("value") if d.type == "variable_declarator" else None
                if v is not None and v.type in _CLASS_TYPES:
                    cls = v
        body = cls.child_by_field_name("body")
        if body is not None:
            for member in body.named_children:
                for mname, mnode, _k in _named_defs(member):
                    ms, me = _lines(mnode)
                    sym.children.append(Symbol(mname, "method", ms, me, name, _calls_in(mnode)))
        return sym

    # --- top-level definitions
    for child in root.named_children:
        for name, node, kind in _named_defs(child):
            if not name:
                continue
            if kind == "class":
                pf.symbols.append(class_symbol(name, node, None))
            elif kind in ("interface", "type", "enum", "schema"):
                s, e = _lines(node)
                pf.symbols.append(Symbol(name, kind, s, e, None, _calls_in(node) if kind == "schema" else []))
                if kind == "schema":
                    pf.models.append({"name": name, "kind": "mongoose-schema", "start_line": s, "end_line": e})
            else:
                pf.symbols.append(func_symbol(name, node, None, kind))

    # --- whole-tree facts: imports, routes, models, client calls, entry points
    stack = [root]
    while stack:
        n = stack.pop()
        stack.extend(n.children)
        if n.type == "import_statement":
            src = n.child_by_field_name("source")
            if src is not None:
                pf.imports.append(_string_value(src) or "")
            continue
        if n.type != "call_expression":
            continue
        fn = n.child_by_field_name("function")
        first, args = _first_arg(n)
        if fn is None:
            continue
        if fn.type == "identifier":
            name = _txt(fn)
            if name == "require" and first is not None and _string_value(first):
                pf.imports.append(_string_value(first))
            elif name == "fetch" and first is not None:
                url = _string_value(first)
                if url:
                    method = "GET"
                    for a in args[1:]:
                        m = re.search(r"method\s*:\s*['\"`](\w+)", _txt(a))
                        if m:
                            method = m.group(1).upper()
                    pf.client_calls.append({"method": method, "url": url, "line": n.start_point.row + 1})
            elif name == "axios" and first is not None and first.type == "object":
                body = _txt(first)
                um = re.search(r"url\s*:\s*(`[^`]*`|'[^']*'|\"[^\"]*\")", body)
                mm = re.search(r"method\s*:\s*['\"`](\w+)", body)
                if um:
                    url = re.sub(r"\$\{[^}]*\}", "{}", um.group(1)[1:-1])
                    pf.client_calls.append({"method": (mm.group(1) if mm else "GET").upper(), "url": url,
                                            "line": n.start_point.row + 1})
            elif name in ("createRoot", "render", "hydrateRoot") and not pf.entry_point:
                pf.entry_point = "React root"
        elif fn.type == "member_expression":
            obj, prop = _txt(fn.child_by_field_name("object")), _txt(fn.child_by_field_name("property"))
            url = _string_value(first) if first is not None else None
            if prop in HTTP_METHODS and _ROUTER_OBJECTS.match(obj) and url is not None and url.startswith("/"):
                stmt = n
                while stmt.parent is not None and stmt.parent.type not in ("program", "statement_block"):
                    stmt = stmt.parent
                s, e = _lines(stmt)
                pf.routes.append({"method": prop.upper(), "path": url, "handler": None, "start_line": s,
                                  "end_line": e, "framework": "express"})
            elif obj == "axios" and prop in HTTP_METHODS and url:
                pf.client_calls.append({"method": prop.upper(), "url": url, "line": n.start_point.row + 1})
            elif prop == "model" and url is not None and obj in ("mongoose", "db", "connection"):
                s, e = _lines(n)
                pf.models.append({"name": url, "kind": "mongoose-model", "start_line": s, "end_line": e})
            elif prop == "listen" and obj in ("app", "server") and not pf.entry_point:
                pf.entry_point = f"{obj}.listen"
            elif prop in ("createRoot", "render") and obj in ("ReactDOM", "ReactDOMClient") and not pf.entry_point:
                pf.entry_point = "React root"
    pf.imports = _dedupe(pf.imports)
    pf.routes.sort(key=lambda r: r["start_line"])
    return pf


def parse_file(path: str, text: str) -> ParsedFile:
    lang = detect_language(path)
    if lang == "python":
        return parse_python(path, text)
    if lang in ("javascript", "typescript", "tsx"):
        return parse_js_like(path, text, lang)
    return ParsedFile(path, lang, text.count("\n") + 1, is_test=is_test_path(path))
