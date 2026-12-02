"""Fetch a GitHub repository archive safely.

Security properties:
- SSRF: only `https://github.com/<owner>/<repo>[/tree/<ref>]` URLs are accepted (strict character sets, no
  userinfo/ports/other hosts). Requests go only to a fixed allow-list of GitHub hosts, and redirects are
  followed manually and re-checked against that allow-list (an open redirect cannot reach internal hosts).
- Size limits on the download and on the extracted archive (zip-bomb protection: total size, file count,
  per-file compression ratio).
- Zip-slip: every member path is checked to stay inside the extraction directory; symlink members are skipped.
"""
from __future__ import annotations

import logging
import os
import re
import stat
import time
import zipfile
from urllib.parse import urljoin, urlparse

import requests

logger = logging.getLogger("RepoReader.downloader")


class DownloadError(Exception):
    """A user-facing download failure (message is safe to show in the UI)."""


DOWNLOAD_RETRIES = 3
ALLOWED_HOSTS = {"github.com", "codeload.github.com", "api.github.com", "objects.githubusercontent.com"}
_NAME = r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,99})"
_URL_RE = re.compile(rf"^https://(?:www\.)?github\.com/(?P<owner>{_NAME})/(?P<repo>{_NAME}?)(?:\.git)?"
                     r"(?:/tree/(?P<ref>[A-Za-z0-9._/\-]{1,200}))?/?\Z")


def parse_github_url(url: str) -> tuple[str, str]:
    owner, repo, _ref = parse_github_target(url)
    return owner, repo


def parse_github_ref(url: str) -> str | None:
    return parse_github_target(url)[2]


def parse_github_target(url: str) -> tuple[str, str, str | None]:
    """Validate and split a GitHub URL. Raises ValueError for anything that is not a plain github.com repo URL."""
    url = (url or "").strip()
    m = _URL_RE.match(url)
    if not m:
        raise ValueError("Only public https://github.com/<owner>/<repo> URLs are supported.")
    owner, repo, ref = m.group("owner"), m.group("repo"), m.group("ref")
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not repo or ".." in owner or ".." in repo or (ref and (".." in ref or ref.startswith("/") or "//" in ref)):
        raise ValueError("Invalid GitHub repository URL.")
    return owner, repo, (ref.rstrip("/") if ref else None)


def _check_host(url: str) -> None:
    p = urlparse(url)
    if p.scheme != "https" or (p.hostname or "").lower() not in ALLOWED_HOSTS or p.port not in (None, 443) or p.username:
        raise DownloadError("Refusing to download from a non-GitHub location.")


def _get(url: str, headers: dict | None = None, max_redirects: int = 5) -> requests.Response:
    """GET with retries for connection errors and manual, allow-listed redirect handling."""
    for _ in range(max_redirects + 1):
        _check_host(url)
        last_err: Exception | None = None
        for attempt in range(1, DOWNLOAD_RETRIES + 1):
            try:
                resp = requests.get(url, headers=headers, stream=True, timeout=(10, 60), allow_redirects=False)
                break
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
                last_err = e
                if attempt < DOWNLOAD_RETRIES:
                    wait = 2 ** attempt
                    logger.warning("Network error fetching %s (attempt %d/%d), retrying in %ds", urlparse(url).hostname,
                                   attempt, DOWNLOAD_RETRIES, wait)
                    time.sleep(wait)
        else:
            if isinstance(last_err, requests.exceptions.Timeout):
                raise DownloadError("Timed out downloading from GitHub. Check your internet connection and retry.")
            raise DownloadError("Could not reach github.com (DNS/network error). Check your internet connection and retry.")
        if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
            nxt = urljoin(url, resp.headers["location"])
            resp.close()
            # never forward credentials to a different host
            if headers and urlparse(nxt).hostname != urlparse(url).hostname:
                headers = {k: v for k, v in headers.items() if k.lower() != "authorization"}
            url = nxt
            continue
        return resp
    raise DownloadError("Too many redirects while downloading from GitHub.")


def download_github_zip(owner: str, repo: str, download_path: str, token: str | None = None,
                        ref: str | None = None, max_bytes: int = 200 * 1024 * 1024) -> None:
    # Public repos: archive URL (codeload) is not subject to the 60 req/h anonymous REST API limit.
    archive_url = f"https://github.com/{owner}/{repo}/archive/{ref if ref else 'HEAD'}.zip"
    response = _get(archive_url)
    archive_status = response.status_code

    if response.status_code != 200:
        response.close()
        url = f"https://api.github.com/repos/{owner}/{repo}/zipball{('/' + ref) if ref else ''}"
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = _get(url, headers)
        if response.status_code == 401 and token:
            logger.warning("GitHub rejected the provided token (401); retrying anonymously")
            response.close()
            headers.pop("Authorization", None)
            response = _get(url, headers)

    if response.status_code != 200:
        where = f"'{owner}/{repo}'" + (f" (branch '{ref}')" if ref else "")
        not_found = (f"Repository {where} was not found on GitHub (check the URL/branch, or it may be private - "
                     "private repos need a GitHub token).")
        status = response.status_code
        response.close()
        if status == 404 or (status == 403 and archive_status == 404 and not token):
            raise DownloadError(not_found)
        if status == 403:
            raise DownloadError("GitHub API rate limit reached or access forbidden. Set a valid GITHUB_TOKEN or wait a while.")
        if status == 401:
            raise DownloadError("GitHub authentication failed (invalid GitHub token).")
        raise DownloadError(f"Failed to download repository {where}. GitHub returned HTTP {status}.")

    declared = int(response.headers.get("content-length") or 0)
    if declared and declared > max_bytes:
        response.close()
        raise DownloadError(f"Repository archive is too large ({declared // (1024 * 1024)} MB > {max_bytes // (1024 * 1024)} MB).")
    os.makedirs(os.path.dirname(download_path), exist_ok=True)
    written = 0
    try:
        with open(download_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                written += len(chunk)
                if written > max_bytes:
                    raise DownloadError(f"Repository archive exceeds the {max_bytes // (1024 * 1024)} MB limit.")
                f.write(chunk)
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, requests.exceptions.ChunkedEncodingError):
        raise DownloadError("Connection to GitHub dropped while downloading the archive. Retry indexing.") from None
    finally:
        response.close()
    logger.info("Downloaded %s/%s archive (%.1f MB)", owner, repo, written / 1e6)


def safe_extract(zip_path: str, extract_to: str, max_total_bytes: int = 500 * 1024 * 1024,
                 max_files: int = 50000, max_ratio: int = 200) -> str:
    """Extract with zip-slip, symlink and zip-bomb protection; return the repository root directory."""
    os.makedirs(extract_to, exist_ok=True)
    base = os.path.realpath(extract_to)
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile:
        raise DownloadError("GitHub returned an invalid archive (incomplete download). Retry indexing.") from None
    with zf:
        members = zf.infolist()
        if len(members) > max_files:
            raise DownloadError(f"Archive has too many entries ({len(members)} > {max_files}).")
        total = 0
        for m in members:
            mode = (m.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                continue  # never materialise symlinks from untrusted archives
            name = m.filename.replace("\\", "/")
            if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in name.split("/"):
                raise DownloadError("Archive contains unsafe paths; refusing to extract.")
            target = os.path.realpath(os.path.join(base, name))
            if target != base and not target.startswith(base + os.sep):
                raise DownloadError("Archive contains unsafe paths; refusing to extract.")
            total += m.file_size
            if total > max_total_bytes:
                raise DownloadError(f"Repository is too large when extracted (> {max_total_bytes // (1024 * 1024)} MB).")
            if m.compress_size and m.file_size / max(m.compress_size, 1) > max_ratio and m.file_size > 10 * 1024 * 1024:
                raise DownloadError("Archive looks like a zip bomb; refusing to extract.")
            if m.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(m) as src, open(target, "wb") as dst:
                while True:
                    buf = src.read(65536)
                    if not buf:
                        break
                    dst.write(buf)
    contents = os.listdir(extract_to)
    if len(contents) == 1 and os.path.isdir(os.path.join(extract_to, contents[0])):
        return os.path.join(extract_to, contents[0])
    return extract_to


# Backwards-compatible name used by older code paths.
extract_zip = safe_extract
