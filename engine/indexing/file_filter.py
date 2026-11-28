"""Decide which repository files are indexed.

Excluded: dependency/build output, VCS metadata, lockfiles, binaries/media, minified bundles, oversized files,
symlinks, and anything that commonly holds secrets (.env*, private keys, credential files). README/CHANGELOG
prose is excluded on purpose: on code questions it out-ranks the implementation files (measured on the
pre-upgrade system), and the architecture view is built from code, not prose.
"""
from __future__ import annotations

import os
import re

MAX_FILE_SIZE_BYTES = int(os.getenv("MAX_INDEX_FILE_BYTES", str(512 * 1024)))

EXCLUDED_DIRS = {
    "node_modules", "bower_components", ".git", "dist", "build", "venv", ".venv", "env", "__pycache__", ".idea",
    ".vscode", "coverage", ".github", "out", "bin", "obj", ".next", ".nuxt", "target", "vendor", "site-packages",
    ".tox", ".mypy_cache", ".pytest_cache", "migrations", ".gradle", ".terraform", ".cache", ".parcel-cache",
    ".svelte-kit", ".turbo", "htmlcov", ".eggs",
}

EXCLUDED_FILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "cargo.lock", "composer.lock", "gemfile.lock",
    "pipfile.lock", ".ds_store", ".gitignore", ".gitattributes", "license", "license.md", "license.txt",
    "readme.md", "readme.rst", "readme.txt", "contributing.md", "contributing.rst", "changelog.md", "changelog.rst",
    "changes.md", "changes.rst", "history.md", "history.rst", "code_of_conduct.md",
}

# Files whose whole purpose is to hold credentials: never indexed, never sent to any model.
SENSITIVE_NAME_RE = re.compile(
    r"^(\.env(\..*)?|.*\.(pem|key|p12|pfx|jks|keystore|crt|cer|der|kdbx|ovpn)|id_(rsa|dsa|ecdsa|ed25519)(\.pub)?|"
    r"\.npmrc|\.pypirc|\.netrc|\.htpasswd|\.git-credentials|credentials(\.json|\.yml|\.yaml)?|"
    r"secrets?\.(json|ya?ml|toml|env)|service[-_]?account.*\.json|.*\.tfstate(\.backup)?|\.dockercfg)$",
    re.IGNORECASE,
)

EXCLUDED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".tiff", ".bmp", ".psd",
    ".mp3", ".mp4", ".wav", ".avi", ".mkv", ".mov", ".flac", ".ogg", ".webm",
    ".zip", ".tar", ".gz", ".rar", ".7z", ".tgz", ".bz2", ".xz",
    ".exe", ".dll", ".so", ".dylib", ".pyc", ".pyo", ".o", ".a", ".bin", ".class", ".jar", ".war", ".pdb", ".wasm",
    ".ttf", ".woff", ".woff2", ".eot", ".otf",
    ".pdf", ".docx", ".xlsx", ".pptx", ".db", ".sqlite", ".sqlite3", ".csv", ".parquet", ".npy", ".pkl", ".onnx",
    ".pt", ".pth", ".safetensors", ".h5", ".ckpt", ".lock", ".map", ".snap",
}

GENERATED_SUFFIXES = (".min.js", ".min.css", ".bundle.js", "_pb2.py", "_pb2_grpc.py", ".pb.go", ".generated.ts",
                      ".generated.js", ".d.ts.map")


def is_sensitive_file(name: str) -> bool:
    return bool(SENSITIVE_NAME_RE.match(os.path.basename(name)))


def exclusion_reason(rel_path: str, abs_path: str | None = None) -> str | None:
    """Return why a file is excluded, or None if it should be indexed."""
    norm = rel_path.replace("\\", "/")
    parts = norm.split("/")
    if any(p in EXCLUDED_DIRS for p in parts[:-1]):
        return "excluded_dir"
    name = parts[-1].lower()
    if is_sensitive_file(name):
        return "sensitive"
    if name in EXCLUDED_FILES:
        return "metadata"
    _, ext = os.path.splitext(name)
    if ext in EXCLUDED_EXTENSIONS:
        return "binary_or_media"
    if name.endswith(GENERATED_SUFFIXES):
        return "generated"
    if abs_path is not None:
        if os.path.islink(abs_path):
            return "symlink"
        try:
            size = os.path.getsize(abs_path)
        except OSError:
            return "unreadable"
        if size == 0:
            return "empty"
        if size > MAX_FILE_SIZE_BYTES:
            return "too_large"
        if _looks_binary(abs_path):
            return "binary_or_media"
    return None


def _looks_binary(path: str) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(8192)
    except OSError:
        return True
    return b"\x00" in head


def looks_minified(text: str) -> bool:
    """Single giant lines are bundles/generated data, not hand-written source."""
    lines = text.splitlines() or [""]
    longest = max(len(line) for line in lines)
    return longest > 5000 or (len(text) > 20000 and len(lines) < 10)
