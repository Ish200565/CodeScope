from app.analysis.models import ReviewContext
from app.github.client import post_review
from app.review.formatting import finding_comment, review_body
from app.review.schema import SEVERITY_RANK, Finding

MAX_INLINE = 15


def split_findings(review: ReviewContext, findings: list[Finding]) -> tuple[list[Finding], list[Finding]]:
    """(inline, summary_only). Inline needs a changed line that is visible in the diff."""
    visible = {fc.path: set(fc.diff_lines) for fc in review.files}
    ordered = sorted(findings, key=lambda f: (-SEVERITY_RANK[f.severity], f.path, f.line))
    inline: list[Finding] = []
    rest: list[Finding] = []
    for f in ordered:
        if f.on_changed_line and f.line in visible.get(f.path, set()) and len(inline) < MAX_INLINE:
            inline.append(f)
        else:
            rest.append(f)
    return inline, rest


def post_findings(repo, pr_number, head_sha, review: ReviewContext, findings: list[Finding], installation_id) -> dict:
    if not findings:
        return {"posted": False, "reason": "no findings"}
    inline, rest = split_findings(review, findings)
    comments = [
        {"path": f.path, "line": f.line, "side": "RIGHT", "body": finding_comment(f)}
        for f in inline
    ]
    review_id = post_review(
        repo, pr_number, head_sha, review_body(inline + rest, len(inline)), comments, installation_id
    )
    return {"posted": True, "review_id": review_id, "inline": len(inline), "summary_only": len(rest)}