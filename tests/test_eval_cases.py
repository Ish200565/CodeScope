from app.analysis.context import build_contexts
from evals.loader import load_all


def test_cases_exist_and_labels_point_at_changed_lines():
    cases = load_all()
    assert len(cases) >= 3
    for case in cases:
        ctxs = build_contexts(case["diff"], lambda p, c=case: c["source"])
        changed = {ln for ctx in ctxs for fn in ctx.functions for ln in fn.changed_lines}
        for exp in case["expected"]:
            assert exp["line"] in changed, f"{case['id']}: label line {exp['line']} not in changed lines"