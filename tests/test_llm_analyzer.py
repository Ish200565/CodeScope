import groq
import httpx
import pytest
from langchain_core.exceptions import OutputParserException

from app.analysis.review_context import build_review_context
from app.config import settings
from app.review.analyzer import MAX_ATTEMPTS, analyze_function, combine, llm_review, number_lines
from app.review.llm_schema import FunctionReview, LLMFinding
from app.review.schema import Finding
from app.worker.exceptions import PermanentError, TransientError
from tests.test_analysis import AUTH_DIFF, AUTH_SRC


class FakeChain:
    """Stands in for `prompt | model.with_structured_output(...)`. Outcomes are used in order."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def invoke(self, inputs):
        self.calls.append(inputs)
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def bandit_item():
    return {
        "line_number": 5, "line_range": [5], "test_id": "B324", "test_name": "hashlib",
        "issue_severity": "HIGH", "issue_confidence": "HIGH", "issue_text": "weak md5", "code": "x",
    }


def context():
    r = build_review_context("o/r", 1, "abc", AUTH_DIFF, lambda p: AUTH_SRC,
                             scan=lambda s: {"auth.py": [bandit_item()]})
    return r, r.files[0], r.files[0].functions[0]      # hash_password: lines 4-5, changed [5]


def result_at(line, n=1):
    item = LLMFinding(line=line, severity="high", category="security", title="Weak hash",
                      explanation="MD5 is broken.", suggestion="hashlib.sha256(x)")
    return FunctionReview(findings=[item] * n)


def groq_error(cls, status):
    resp = httpx.Response(status, request=httpx.Request("POST", "https://api.groq.com"))
    return cls("boom", response=resp, body=None)


def test_number_lines():
    assert number_lines("a\nb", 10) == "10 | a\n11 | b"


def test_prompt_inputs_contain_numbered_code_and_hints():
    _, fc, fn = context()
    chain = FakeChain(FunctionReview())
    analyze_function(chain, fc, fn)
    sent = chain.calls[0]
    assert "4 | def hash_password" in sent["code"]
    assert "B324" in sent["hints"] and sent["changed_lines"] == "5"


def test_findings_are_converted_and_tagged():
    _, fc, fn = context()
    findings, error = analyze_function(FakeChain(result_at(5)), fc, fn)
    f = findings[0]
    assert error is None
    assert (f.path, f.line, f.source, f.function, f.on_changed_line) == ("auth.py", 5, "llm", "hash_password", True)


def test_invented_line_numbers_are_dropped():
    _, fc, fn = context()
    assert analyze_function(FakeChain(result_at(99)), fc, fn)[0] == []


def test_unchanged_line_inside_function_is_flagged_not_changed():
    _, fc, fn = context()
    f = analyze_function(FakeChain(result_at(4)), fc, fn)[0][0]      # the `def` line
    assert f.on_changed_line is False


def test_findings_per_function_are_capped():
    _, fc, fn = context()
    assert len(analyze_function(FakeChain(result_at(5, n=8)), fc, fn)[0]) == 5


def test_bad_output_is_retried_then_succeeds():
    _, fc, fn = context()
    chain = FakeChain(OutputParserException("bad json"), result_at(5))
    findings, error = analyze_function(chain, fc, fn)
    assert len(chain.calls) == 2 and len(findings) == 1 and error is None


def test_gives_up_after_max_attempts():
    _, fc, fn = context()
    chain = FakeChain(OutputParserException("bad json"))
    findings, error = analyze_function(chain, fc, fn)
    assert findings == [] and "bad model output" in error and len(chain.calls) == MAX_ATTEMPTS


def test_rate_limit_is_transient():
    _, fc, fn = context()
    with pytest.raises(TransientError):
        analyze_function(FakeChain(groq_error(groq.RateLimitError, 429)), fc, fn)


def test_missing_model_is_permanent():
    _, fc, fn = context()
    with pytest.raises(PermanentError):
        analyze_function(FakeChain(groq_error(groq.NotFoundError, 404)), fc, fn)


def test_llm_review_visits_every_changed_function():
    r, _, _ = context()
    chain = FakeChain(FunctionReview())
    findings, errors = llm_review(r, chain)
    assert len(chain.calls) == 2 and findings == [] and errors == []   # hash_password, UserStore.add


def test_llm_review_respects_function_limit(monkeypatch):
    monkeypatch.setattr(settings, "llm_max_functions", 1)
    r, _, _ = context()
    chain = FakeChain(FunctionReview())
    _, errors = llm_review(r, chain)
    assert len(chain.calls) == 1 and "skipped" in errors[0]


def make(line, source):
    return Finding(path="auth.py", line=line, severity="high", category="security",
                   title="t", explanation="e", source=source)


def test_scanner_finding_dropped_when_llm_covers_it():
    assert [f.source for f in combine([make(5, "llm")], [make(6, "bandit")])] == ["llm"]


def test_scanner_finding_kept_when_llm_missed_it():
    assert len(combine([make(5, "llm")], [make(20, "bandit")])) == 2