from app.analysis.models import ReviewContext
from app.review.schema import Finding

_SEVERITY = {"LOW": "low", "MEDIUM": "medium", "HIGH": "high"}


def scanner_review(ctx: ReviewContext) -> list[Finding]:
    """Baseline reviewer: bandit findings only. The LLM agent gets compared against this."""
    findings: list[Finding] = []
    for fc in ctx.files:
        for b in fc.bandit_findings:
            findings.append(
                Finding(
                    path=fc.path,
                    line=b.line,
                    severity=_SEVERITY.get(b.severity.upper(), "low"),
                    category="security",
                    title=f"{b.test_id}: {b.test_name}",
                    explanation=b.message,
                    rule_id=b.test_id,
                    source="bandit",
                    function=b.function,
                    on_changed_line=b.on_changed_line,
                )
            )
    return findings