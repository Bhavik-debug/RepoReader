"""Code-aware lexical retrieval (Okapi BM25) and exact identifier matching.

Tokenisation keeps exact identifiers AND their sub-words, so `parseGithubUrl`, `parse_github_url` and the
question "parse github url" all meet: tokens = {parsegithuburl, parse, github, url}. File paths and symbol
names are indexed as boosted fields, because questions often name them.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

_IDENT_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*|\d+")
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "is", "are", "was", "be", "by", "it", "this",
    "that", "with", "as", "at", "from", "how", "what", "which", "where", "when", "who", "why", "does", "do", "did",
    "can", "i", "we", "you", "me", "my", "our", "its", "into", "after", "before", "about", "there", "here", "if",
    "then", "else", "so", "than", "not", "no", "yes", "should", "would", "could", "will", "file", "files", "code",
    "function", "functions", "implemented", "implementation", "handled", "handle", "handles", "work", "works",
    "used", "use", "defined", "happens", "called", "inside", "between", "every", "each", "any", "all", "some",
    # very common code tokens that carry no signal
    "const", "let", "var", "return", "self", "def", "import", "export", "true", "false", "null", "none",
    "undefined", "new", "await", "async", "try", "catch", "except", "raise", "throw", "elif", "pass",
}


def split_identifier(tok: str) -> list[str]:
    parts: list[str] = []
    for piece in re.split(r"[_$]+", tok):
        parts.extend(_CAMEL_RE.findall(piece))
    return [p.lower() for p in parts if p]


def tokenize(text: str) -> list[str]:
    out: list[str] = []
    for tok in _IDENT_RE.findall(text):
        low = tok.lower()
        subs = split_identifier(tok)
        if len(subs) > 1:
            out.append(low)
            out.extend(s for s in subs if s not in STOPWORDS and len(s) > 1)
        elif low not in STOPWORDS and len(low) > 1:
            out.append(low)
    return out


def chunk_document(c: dict) -> list[str]:
    path_tokens = tokenize(c["file_path"].replace("/", " ").replace(".", " "))
    sym_tokens = tokenize(" ".join([c.get("symbol_name") or ""] + (c.get("symbols") or [])))
    # field boosting by repetition: path x2, symbols x3
    return tokenize(c.get("raw_code_content", "")) + path_tokens * 2 + sym_tokens * 3


class BM25Index:
    def __init__(self, chunks: list[dict], k1: float = 1.2, b: float = 0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        self.tf: list[Counter] = []
        self.df: Counter = Counter()
        self.postings: dict[str, list[int]] = defaultdict(list)
        lengths = []
        for i, c in enumerate(chunks):
            tf = Counter(chunk_document(c))
            self.tf.append(tf)
            lengths.append(sum(tf.values()))
            for term in tf:
                self.df[term] += 1
                self.postings[term].append(i)
        self.lengths = lengths
        self.avgdl = (sum(lengths) / len(lengths)) if lengths else 1.0
        self.n = len(chunks)
        # exact identifier lookup: symbol name (case-sensitive) -> chunk indexes defining it
        self.symbol_index: dict[str, list[int]] = defaultdict(list)
        self.path_index: dict[str, list[int]] = defaultdict(list)
        for i, c in enumerate(chunks):
            for s in [c.get("symbol_name")] + list(c.get("symbols") or []):
                if s:
                    self.symbol_index[s].append(i)
                    self.symbol_index[s.split(" ")[-1]].append(i)  # "POST /api/x" also reachable via "/api/x"
            self.path_index[c["file_path"]].append(i)
            self.path_index[c["file_path"].rsplit("/", 1)[-1]].append(i)

    def idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def search(self, query: str, limit: int) -> list[tuple[int, float]]:
        terms = tokenize(query)
        if not terms:
            return []
        scores: dict[int, float] = defaultdict(float)
        for term in set(terms):
            idf = self.idf(term)
            for i in self.postings.get(term, []):
                f = self.tf[i][term]
                denom = f + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.avgdl)
                scores[i] += idf * f * (self.k1 + 1) / denom
        return sorted(scores.items(), key=lambda kv: -kv[1])[:limit]

    def exact_matches(self, query: str, limit: int) -> list[tuple[int, float]]:
        """Chunks that DEFINE an identifier or are IN a file the question names verbatim.

        Only identifier-looking tokens count (camelCase, snake_case, dotted/slashed paths, or names that exist
        as symbols), so ordinary English words in the question do not trigger matches.
        """
        hits: dict[int, float] = defaultdict(float)
        raw_tokens = set(re.findall(r"[A-Za-z_$][\w$]*(?:[./][\w$]+)*|/[\w/:{}\-]+", query))
        for tok in raw_tokens:
            identifier_like = ("_" in tok or re.search(r"[a-z][A-Z]", tok) or "/" in tok or "." in tok
                               or tok[:1].isupper())
            if tok in self.symbol_index and (identifier_like or len(tok) >= 6):
                for i in self.symbol_index[tok]:
                    hits[i] += 2.0
            if tok in self.path_index and ("/" in tok or "." in tok):
                for i in self.path_index[tok]:
                    hits[i] += 1.0
            # dotted access like Config.from_prefixed_env -> look up the last part
            if "." in tok and "/" not in tok:
                last = tok.rsplit(".", 1)[-1]
                for i in self.symbol_index.get(last, []):
                    hits[i] += 1.5
        return sorted(hits.items(), key=lambda kv: -kv[1])[:limit]
