"""Download/extraction hardening and storage path safety."""
import stat
import zipfile

import pytest

from downloader import DownloadError, _check_host, parse_github_target, safe_extract
from indexing.store import InvalidRepoId, RepoStore


@pytest.mark.parametrize("url,expected", [
    ("https://github.com/expressjs/cors", ("expressjs", "cors", None)),
    ("https://github.com/pallets/flask.git", ("pallets", "flask", None)),
    ("https://github.com/owner/repo/tree/feature/x-1", ("owner", "repo", "feature/x-1")),
    ("https://www.github.com/o/r/", ("o", "r", None)),
])
def test_accepts_plain_github_urls(url, expected):
    assert parse_github_target(url) == expected


@pytest.mark.parametrize("url", [
    "http://github.com/a/b", "https://github.com/a", "https://evil.com/github.com/a/b", "https://github.com/a/b?x=1",
    "https://github.com/a/b/tree/../../etc", "https://github.com/../b", "https://127.0.0.1/a/b", "github.com/a/b",
    "https://github.com/a/b/blob/main/x.py", "https://github.com/a/b\n.evil",
])
def test_rejects_everything_else(url):
    with pytest.raises(ValueError):
        parse_github_target(url)


def test_redirects_are_checked_against_allowlist():
    _check_host("https://codeload.github.com/a/b/zip/HEAD")
    for bad in ["http://codeload.github.com/x", "https://169.254.169.254/", "https://localhost/x", "https://evil.com/x"]:
        with pytest.raises(DownloadError):
            _check_host(bad)


def _zip(path, entries):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data, mode in entries:
            info = zipfile.ZipInfo(name)
            if mode is not None:
                info.external_attr = mode << 16
            z.writestr(info, data)


def test_zip_slip_is_rejected(tmp_path):
    _zip(tmp_path / "a.zip", [("repo/ok.py", "x", None), ("repo/../../evil.py", "x", None)])
    with pytest.raises(DownloadError):
        safe_extract(str(tmp_path / "a.zip"), str(tmp_path / "out"))
    assert not (tmp_path / "evil.py").exists()


def test_symlinks_are_not_materialised(tmp_path):
    _zip(tmp_path / "a.zip", [("repo/ok.py", "x", None), ("repo/link", "/etc/passwd", stat.S_IFLNK | 0o777)])
    root = safe_extract(str(tmp_path / "a.zip"), str(tmp_path / "out"))
    assert (tmp_path / "out/repo/ok.py").exists() and not (tmp_path / "out/repo/link").exists()
    assert root.endswith("repo")


def test_extraction_size_limits(tmp_path):
    _zip(tmp_path / "big.zip", [("repo/a.txt", "a" * 2_000_000, None)])
    with pytest.raises(DownloadError):
        safe_extract(str(tmp_path / "big.zip"), str(tmp_path / "out"), max_total_bytes=1_000_000)
    _zip(tmp_path / "many.zip", [(f"repo/{i}.py", "x", None) for i in range(20)])
    with pytest.raises(DownloadError):
        safe_extract(str(tmp_path / "many.zip"), str(tmp_path / "out2"), max_files=10)


def test_store_rejects_traversal_and_bad_ids(tmp_path):
    s = RepoStore(tmp_path)
    for bad in ["../x", "a/b", "", "a" * 200, "x;rm"]:
        with pytest.raises(InvalidRepoId):
            s.repo_dir(bad)
    s.save_manifest("r1", {"files": {"a.py": {}}})
    s.write_source("r1", "a.py", "print(1)\n")
    with pytest.raises(PermissionError):
        s.write_source("r1", "../../escape.py", "x")
    with pytest.raises(FileNotFoundError):
        s.read_source("r1", "../manifest.json")
    assert s.read_source("r1", "a.py") == "print(1)\n"
