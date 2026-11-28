import os
import re
import time
import zipfile
import requests
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class DownloadError(Exception):
    """A user-facing download failure (message is safe to show in the UI)."""


# Transient network failures (DNS hiccup, dropped connection, timeout) are retried this many times.
DOWNLOAD_RETRIES = 3


def _get_with_retries(url: str, headers: Optional[dict] = None) -> requests.Response:
    """
    GET with streaming + retries for connection-level errors. HTTP error statuses are NOT retried here;
    the caller decides what a 404/403/401 means.
    """
    last_err = None
    for attempt in range(1, DOWNLOAD_RETRIES + 1):
        try:
            return requests.get(url, headers=headers, stream=True, timeout=60, allow_redirects=True)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            last_err = e
            if attempt < DOWNLOAD_RETRIES:
                wait = 2 ** attempt
                logger.warning(f"Network error fetching {url} (attempt {attempt}/{DOWNLOAD_RETRIES}): {type(e).__name__}. Retrying in {wait}s...")
                time.sleep(wait)
    if isinstance(last_err, requests.exceptions.Timeout):
        raise DownloadError("Timed out downloading from GitHub. Check your internet connection and retry.")
    raise DownloadError("Could not reach github.com (DNS/network error). Check your internet connection and retry.")

def parse_github_url(url: str):
    """
    Parses a GitHub URL to extract the owner and repository name.
    Supported formats:
    - https://github.com/owner/repo
    - https://github.com/owner/repo.git
    - http://github.com/owner/repo/tree/branch
    Returns (owner, repo). Use parse_github_ref() to also get the branch/tag from a /tree/ URL.
    """
    url = url.strip().rstrip('/') #removes spaces and /
    if url.endswith('.git'):
        url = url[:-4] #take everything except last 4 chars(removes .git)

    match = re.search(r'github\.com/([^/\s]+)/([^/\s#?]+)', url)
    if not match:
        raise ValueError(f"Invalid GitHub URL: {url}")

    owner = match.group(1)
    repo = match.group(2)
    if not owner or not repo or owner.startswith('.') or repo.startswith('.'):
        raise ValueError(f"Invalid GitHub URL: {url}")

    return owner, repo


def parse_github_ref(url: str) -> Optional[str]:
    """Branch or tag from a '.../tree/<ref>' URL, or None for the default branch."""
    match = re.search(r'github\.com/[^/]+/[^/]+/tree/([^\s#?]+)', url.strip())
    return match.group(1).rstrip('/') if match else None

# download_path → where ZIP file will be saved
# token → optional GitHub access token
def download_github_zip(owner: str, repo: str, download_path: str, token: Optional[str] = None, ref: Optional[str] = None):
    """
    Downloads the repository zipball from GitHub to download_path.
    ref: branch/tag to download (None = default branch).
    """
    # 1) Public repos: the plain archive URL (served by codeload.github.com) is NOT subject to the
    #    60 req/hour unauthenticated REST API limit, so it is the most reliable path for a demo.
    archive_url = f"https://github.com/{owner}/{repo}/archive/{ref if ref else 'HEAD'}.zip"
    logger.info(f"Downloading archive from {archive_url}")
    response = _get_with_retries(archive_url)
    archive_status = response.status_code

    # 2) Private repos (404 on the public archive) or anything unexpected: fall back to the REST API zipball,
    #    which supports a token. Without a token this path is rate-limited (60/hour per IP).
    if response.status_code != 200:
        logger.warning(f"Public archive download returned {response.status_code}; trying the GitHub API zipball{' with token' if token else ''}...")
        url = f"https://api.github.com/repos/{owner}/{repo}/zipball{('/' + ref) if ref else ''}" #Visiting this URL downloads the repository as a ZIP.
        #Creating HTTP headers. Headers tell that we want json compatible responses
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"
        }
        if token:#Tokens are used for private repositories and also to avoid rate limiting
            headers["Authorization"] = f"Bearer {token}"
        response = _get_with_retries(url, headers)

        # An expired/revoked token makes GitHub reject even public repos (401). Retry anonymously once.
        if response.status_code == 401 and token:
            logger.warning("GitHub rejected the provided token (401 Bad credentials). Retrying without a token...")
            headers.pop("Authorization", None)
            response = _get_with_retries(url, headers)

    if response.status_code != 200:
        where = f"'{owner}/{repo}'" + (f" (branch '{ref}')" if ref else "")
        not_found = f"Repository {where} was not found on GitHub (check the URL/branch, or it may be private - private repos need a GitHub token)."
        if response.status_code == 404:
            raise DownloadError(not_found)
        if response.status_code == 403:
            # The public archive said 404 and we have no token: the API fallback cannot tell us more (a private
            # repo also looks like 404 there), so "not found" is the honest answer - even if the anonymous API
            # quota happens to be exhausted right now.
            if archive_status == 404 and not token:
                raise DownloadError(not_found)
            raise DownloadError("GitHub API rate limit reached or access forbidden. Set a valid GITHUB_TOKEN in .env or wait a while.")
        if response.status_code == 401:
            raise DownloadError("GitHub authentication failed (invalid GITHUB_TOKEN).")
        raise DownloadError(f"Failed to download repository {where}. GitHub returned HTTP {response.status_code}.")

    # Ensure directory exists
    os.makedirs(os.path.dirname(download_path), exist_ok=True)

    # Stream download to avoid high memory consumption
    try:
        with open(download_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout, requests.exceptions.ChunkedEncodingError):
        raise DownloadError("Connection to GitHub dropped while downloading the archive. Check your internet connection and retry.")
    logger.info(f"Successfully downloaded zipball to {download_path}")



def extract_zip(zip_path: str, extract_to: str):
    """
    Extracts zip archive and returns the path to the root directory of the extracted codebase.
    GitHub zipballs have a top-level directory (e.g., owner-repo-sha).
    """
    logger.info(f"Extracting {zip_path} to {extract_to}")
    os.makedirs(extract_to, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(extract_to)
    except zipfile.BadZipFile:
        raise DownloadError("GitHub returned an invalid archive (incomplete download). Retry indexing.")

    # Find the top-level directory created inside extract_to
    contents = os.listdir(extract_to)
    if len(contents) == 1 and os.path.isdir(os.path.join(extract_to, contents[0])):
        extracted_root = os.path.join(extract_to, contents[0])
        logger.info(f"Extracted codebase root: {extracted_root}")
        return extracted_root

    logger.info(f"Extracted codebase root: {extract_to}")
    return extract_to
    