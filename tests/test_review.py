from app.analysis.review_context import build_review_context
from app.github import client
from app.review import poster
from app.review.baseline import scanner_review
from app.review.formatting import finding_comment, review_body
from app.review.schema import Finding
from tests.test_analysis import AUTH_DIFF, AUTH_SRC


def bandit_item(line, severity="HIGH", test_id="B602"):
    return {
        "line_number": line, "line_range": [line], "test_id": test_id, "test_name": "t",
        "issue_severity": severity, "issue_confidence": "HIGH", "issue_text": "msg", "code": "x",
    }


def review_with(items):
    return build_review_context("o/r", 1, "abc", AUTH_DIFF, lambda p: AUTH_SRC,
                                scan=lambda sources: {"auth.py": items})


def make(line, severity="high", on_changed=True):
    return Finding(path="auth.py", line=line, severity=severity, category="security",
                   title="T", explanation="E", on_changed_line=on_changed)


def test_scanner_review_maps_bandit_findings():
    findings = scanner_review(review_with([bandit_item(5, "HIGH", "B324")]))
    f = findings[0]
    assert (f.severity, f.rule_id, f.source, f.on_changed_line) == ("high", "B324", "bandit", True)


def test_blocking_rule():
    assert make(5, "high").is_blocking
    assert not make(5, "medium").is_blocking
    assert not make(5, "high", on_changed=False).is_blocking


def test_split_inline_vs_summary():
    review = review_with([])
    inline, rest = poster.split_findings(
        review,
        [make(5), make(12, on_changed=False), make(9), make(1)],   # 9 and 1 are outside the diff
    )
    assert [f.line for f in inline] == [5]
    assert sorted(f.line for f in rest) == [1, 9, 12]


def test_comment_and_summary_format():
    f = Finding(path="a.py", line=3, severity="high", category="security", title="A | B",
                explanation="why", suggestion="x = 1", rule_id="B1", source="bandit")
    text = finding_comment(f)
    assert "HIGH | security" in text and "```python" in text and "B1" in text
    body = review_body([f], 0)
    assert "A / B" in body and "0 posted inline" in body


def test_post_findings_builds_anchored_comments(monkeypatch):
    sent = {}
    monkeypatch.setattr(poster, "post_review", lambda *a: sent.update(args=a) or 99)
    result = poster.post_findings("o/r", 1, "abc", review_with([]), [make(5), make(12, on_changed=False)], 1)
    comments = sent["args"][4]
    assert result == {"posted": True, "review_id": 99, "inline": 1, "summary_only": 1}
    assert comments[0]["path"] == "auth.py" and comments[0]["line"] == 5 and comments[0]["side"] == "RIGHT"


def test_no_findings_posts_nothing(monkeypatch):
    monkeypatch.setattr(poster, "post_review", lambda *a: (_ for _ in ()).throw(AssertionError("no call")))
    assert poster.post_findings("o/r", 1, "abc", review_with([]), [], 1)["posted"] is False


class FakeResp:
    def __init__(self, status_code, data=None, text=""):
        self.status_code, self._data, self.text = status_code, data or {}, text

    def json(self):
        return self._data


def test_post_review_falls_back_to_summary_on_422(monkeypatch):
    payloads = []

    def fake_request(method, url, inst, **kw):
        payloads.append(kw["json"])
        return FakeResp(422) if len(payloads) == 1 else FakeResp(200, {"id": 7})

    monkeypatch.setattr(client, "_request", fake_request)
    review_id = client.post_review("o/r", 1, "abc", "body", [{"path": "a.py", "line": 1}], 1)
    assert review_id == 7
    assert "comments" in payloads[0] and "comments" not in payloads[1]