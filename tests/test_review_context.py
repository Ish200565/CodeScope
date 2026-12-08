from app.analysis.bandit_runner import BanditError, run_bandit
from app.analysis.review_context import build_review_context
from tests.test_analysis import AUTH_DIFF, AUTH_SRC


def finding(line, test_id="B000", severity="HIGH"):
    return {
        "line_number": line, "line_range": [line], "test_id": test_id, "test_name": "t",
        "issue_severity": severity, "issue_confidence": "HIGH", "issue_text": "msg",
        "code": "x", "issue_cwe": {"id": 327},
    }


def build(scan):
    return build_review_context("o/r", 1, "abc", AUTH_DIFF, lambda p: AUTH_SRC, scan=scan)


def test_finding_on_changed_line_is_kept():
    r = build(lambda sources: {"auth.py": [finding(5)]})
    f = r.files[0].bandit_findings[0]
    assert f.function == "hash_password" and f.on_changed_line is True and f.cwe == 327


def test_preexisting_line_inside_changed_function_is_kept_but_flagged():
    r = build(lambda sources: {"auth.py": [finding(12)]})   # `def add` line, unchanged
    f = r.files[0].bandit_findings[0]
    assert f.function == "UserStore.add" and f.on_changed_line is False


def test_finding_in_untouched_code_is_dropped():
    r = build(lambda sources: {"auth.py": [finding(10)]})   # inside __init__, never touched
    assert r.files[0].bandit_findings == []


def test_bandit_failure_degrades_gracefully():
    def boom(sources):
        raise BanditError("bandit timed out")

    r = build(boom)
    assert r.bandit_error == "bandit timed out"
    assert [fn.name for fn in r.files[0].functions] == ["hash_password", "UserStore.add"]


def test_empty_diff_never_calls_scanner():
    def must_not_run(sources):
        raise AssertionError("scanner should not run")

    r = build_review_context("o/r", 1, "abc", "", lambda p: None, scan=must_not_run)
    assert r.files == []


def test_path_traversal_is_ignored():
    assert run_bandit({"../evil.py": "x = 1\n"}) == {}


def test_real_bandit_flags_shell_true():
    src = "import subprocess\nsubprocess.call('ls', shell=True)\n"
    result = run_bandit({"x.py": src})
    assert any(item["test_id"] == "B602" for item in result.get("x.py", []))