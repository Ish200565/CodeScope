from app.review.schema import Finding


def finding_comment(f: Finding) -> str:
    parts = [f"**{f.severity.upper()} | {f.category}: {f.title}**", "", f.explanation]
    if f.suggestion:
        parts += ["", "Suggested fix:", "```python", f.suggestion.strip(), "```"]
    tag = f"CodeScope | {f.source}" + (f" | {f.rule_id}" if f.rule_id else "")
    parts += ["", f"<sub>{tag}</sub>"]
    return "\n".join(parts)


def review_body(findings: list[Finding], inline_count: int) -> str:
    blocking = sum(1 for f in findings if f.is_blocking)
    lines = [
        f"**CodeScope reviewed this PR: {len(findings)} finding(s), {blocking} blocking.**",
        "",
        "| Severity | Location | Issue |",
        "|---|---|---|",
    ]
    for f in findings:
        where = f"`{f.path}:{f.line}`" + ("" if f.on_changed_line else " (existing code)")
        lines.append(f"| {f.severity} | {where} | {f.title.replace('|', '/')} |")
    if inline_count < len(findings):
        lines += ["", f"{inline_count} posted inline; the others are only listed above."]
    return "\n".join(lines)