import httpx

from app.github.auth import (
    API,
    HEADERS,
    check_response,
    get_installation_token,
    invalidate_token,
)
from app.worker.exceptions import TransientError

STATUS_CONTEXT = "codescope"
MAX_PAGES = 3          # cap at 300 files for the MVP


def _request(method: str, url: str, installation_id: int, accept: str | None = None, **kwargs):
    """Authenticated call. Retries once with a fresh token if the cached one went stale."""
    for attempt in (1, 2):
        headers = {**HEADERS, "Authorization": f"Bearer {get_installation_token(installation_id)}"}
        if accept:
            headers["Accept"] = accept
        try:
            resp = httpx.request(method, f"{API}{url}", headers=headers, timeout=20, **kwargs)
        except httpx.RequestError as e:
            raise TransientError(f"network error talking to GitHub: {e}") from e
        if resp.status_code == 401 and attempt == 1:
            invalidate_token(installation_id)
            continue
        return resp
    return resp


def get_pr_files(repo: str, pr_number: int, installation_id: int) -> list[dict]:
    """Changed files of a PR (paginated). `patch` may be missing for binary/huge files."""
    files: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        resp = _request(
            "GET", f"/repos/{repo}/pulls/{pr_number}/files", installation_id,
            params={"per_page": 100, "page": page},
        )
        check_response(resp)
        batch = resp.json()
        files.extend(
            {
                "filename": f["filename"],
                "status": f["status"],            # added | modified | removed | renamed
                "additions": f.get("additions", 0),
                "deletions": f.get("deletions", 0),
                "patch": f.get("patch"),
            }
            for f in batch
        )
        if len(batch) < 100:
            break
    return files


def get_pr_diff(repo: str, pr_number: int, installation_id: int) -> str:
    """The whole PR as one unified diff (we parse it with unidiff on Day 6)."""
    resp = _request(
        "GET", f"/repos/{repo}/pulls/{pr_number}", installation_id,
        accept="application/vnd.github.v3.diff",
    )
    check_response(resp)
    return resp.text


def get_file_content(repo: str, path: str, ref: str, installation_id: int) -> str | None:
    """Raw file text at a commit. Returns None if it doesn't exist at that ref."""
    resp = _request(
        "GET", f"/repos/{repo}/contents/{path}", installation_id,
        accept="application/vnd.github.raw+json", params={"ref": ref},
    )
    if resp.status_code == 404:
        return None
    check_response(resp)
    return resp.text


def set_status(repo: str, sha: str, state: str, description: str, installation_id: int) -> None:
    resp = _request(
        "POST", f"/repos/{repo}/statuses/{sha}", installation_id,
        json={"state": state, "description": description[:140], "context": STATUS_CONTEXT},
    )
    check_response(resp)


def post_review(repo: str, pr_number: int, commit_id: str, body: str,
                comments: list[dict], installation_id: int) -> int | None:
    """One review with inline comments. A single bad anchor fails the whole call (422)."""
    payload = {"commit_id": commit_id, "body": body[:60000], "event": "COMMENT", "comments": comments}
    resp = _request("POST", f"/repos/{repo}/pulls/{pr_number}/reviews", installation_id, json=payload)
    if resp.status_code == 422 and comments:
        # fall back to the summary alone: its table still lists every finding
        payload = {"commit_id": commit_id, "event": "COMMENT",
                   "body": body[:60000] + "\n\n_Some inline comments could not be placed._"}
        resp = _request("POST", f"/repos/{repo}/pulls/{pr_number}/reviews", installation_id, json=payload)
    check_response(resp)
    return resp.json().get("id")