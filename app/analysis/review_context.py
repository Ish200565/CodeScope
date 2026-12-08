from collections.abc import Callable

from app.analysis.bandit_runner import BanditError, run_bandit
from app.analysis.context import build_contexts
from app.analysis.models import BanditFinding, ReviewContext


def build_review_context(
    repo: str,
    pr_number: int,
    head_sha: str,
    diff_text: str,
    read_file: Callable[[str], str | None],
    scan: Callable[[dict[str, str]], dict[str, list[dict]]] = run_bandit,
) -> ReviewContext:
    """Diff -> changed functions -> bandit findings, all in one object.

    `scan` is injectable so tests don't need a real bandit run.
    """
    sources: dict[str, str | None] = {}

    def cached_read(path: str) -> str | None:        # each file is fetched only once
        if path not in sources:
            sources[path] = read_file(path)
        return sources[path]

    files = build_contexts(diff_text, cached_read)
    review = ReviewContext(repo=repo, pr_number=pr_number, head_sha=head_sha, files=files)

    scannable = {f.path: sources[f.path] for f in files if f.note is None and sources.get(f.path)}
    if not scannable:
        return review

    try:
        raw = scan(scannable)
    except BanditError as e:
        review.bandit_error = str(e)      # degrade gracefully: the review continues without it
        return review

    for ctx in files:
        changed = {ln for fn in ctx.functions for ln in fn.changed_lines} | set(ctx.module_level_changes)
        for item in raw.get(ctx.path, []):
            line = item.get("line_number", 0)
            lines = item.get("line_range") or [line]
            func = next((fn.name for fn in ctx.functions if fn.start_line <= line <= fn.end_line), None)
            on_changed = any(ln in changed for ln in lines)
            if func is None and not on_changed:
                continue                  # pre-existing issue elsewhere in the file
            ctx.bandit_findings.append(
                BanditFinding(
                    line=line,
                    test_id=item.get("test_id", ""),
                    test_name=item.get("test_name", ""),
                    severity=item.get("issue_severity", "LOW"),
                    confidence=item.get("issue_confidence", "LOW"),
                    message=item.get("issue_text", ""),
                    code=(item.get("code") or "")[:300],
                    cwe=(item.get("issue_cwe") or {}).get("id"),
                    function=func,
                    on_changed_line=on_changed,
                )
            )
    return review