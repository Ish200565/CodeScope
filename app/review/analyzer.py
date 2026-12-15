import functools
import logging

import groq
from langchain_core.exceptions import OutputParserException
from langchain_groq import ChatGroq
from pydantic import ValidationError

from app.analysis.models import FileContext, FunctionContext, ReviewContext
from app.config import settings
from app.review.llm_schema import FunctionReview
from app.review.prompts import PROMPT
from app.review.schema import Finding
from app.worker.exceptions import PermanentError, TransientError

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
MAX_FINDINGS_PER_FUNCTION = 5

PERMANENT = (groq.AuthenticationError, groq.PermissionDeniedError, groq.NotFoundError)
TRANSIENT = (groq.RateLimitError, groq.APIConnectionError, groq.InternalServerError)
BAD_OUTPUT = (OutputParserException, ValidationError, groq.BadRequestError)


@functools.lru_cache(maxsize=2)
def get_chain(model: str | None = None):
    llm = ChatGroq(model=model or settings.groq_model, temperature=0, timeout=30, max_retries=1)
    return PROMPT | llm.with_structured_output(FunctionReview)


def number_lines(code: str, start: int) -> str:
    return "\n".join(f"{start + i} | {line}" for i, line in enumerate(code.splitlines()))


def format_hints(bandit_findings) -> str:
    if not bandit_findings:
        return "none"
    return "\n".join(
        f"- line {b.line}: {b.test_id} {b.test_name} ({b.severity}/{b.confidence}): {b.message}"
        for b in bandit_findings
    )


def _to_findings(result: FunctionReview, fc: FileContext, fn: FunctionContext) -> list[Finding]:
    out: list[Finding] = []
    for item in result.findings[:MAX_FINDINGS_PER_FUNCTION]:
        if not (fn.start_line <= item.line <= fn.end_line):
            continue                       # the model invented a line number
        out.append(
            Finding(
                path=fc.path,
                line=item.line,
                severity=item.severity,
                category=item.category,
                title=item.title.strip()[:120],
                explanation=item.explanation.strip(),
                suggestion=item.suggestion,
                source="llm",
                function=fn.name,
                on_changed_line=item.line in fn.changed_lines,
            )
        )
    return out


def analyze_function(chain, fc: FileContext, fn: FunctionContext) -> tuple[list[Finding], str | None]:
    """Review one function. Returns (findings, error_note)."""
    inputs = {
        "path": fc.path,
        "function": fn.name,
        "changed_lines": ", ".join(str(n) for n in fn.changed_lines),
        "code": number_lines(fn.code, fn.start_line),
        "hints": format_hints([b for b in fc.bandit_findings if b.function == fn.name]),
    }
    last_error = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            result = chain.invoke(inputs)
            if result is None:
                raise OutputParserException("model returned nothing")
            break
        except PERMANENT as e:
            raise PermanentError(f"LLM configuration problem: {e}") from e
        except TRANSIENT as e:
            raise TransientError(f"LLM temporarily unavailable: {e}") from e
        except BAD_OUTPUT as e:
            last_error = f"{fn.name}: bad model output ({type(e).__name__})"
            logger.warning("attempt %s/%s for %s: %s", attempt, MAX_ATTEMPTS, fn.name, last_error)
    else:
        return [], last_error              # every attempt gave unusable output
    return _to_findings(result, fc, fn), None


def llm_review(review: ReviewContext, chain=None) -> tuple[list[Finding], list[str]]:
    targets = [(fc, fn) for fc in review.files if fc.note is None for fn in fc.functions]
    skipped = max(0, len(targets) - settings.llm_max_functions)
    targets = targets[: settings.llm_max_functions]
    if not targets:
        return [], []                       # nothing to review: never build the model

    chain = chain or get_chain()
    findings: list[Finding] = []
    errors: list[str] = []
    for fc, fn in targets:
        found, error = analyze_function(chain, fc, fn)
        findings += found
        if error:
            errors.append(error)
    if skipped:
        errors.append(f"{skipped} function(s) skipped (limit {settings.llm_max_functions})")
    return findings, errors


def combine(llm_findings: list[Finding], scanner_findings: list[Finding]) -> list[Finding]:
    """LLM first; the scanner only fills gaps the LLM did not cover (within 2 lines)."""
    merged = list(llm_findings)
    for s in scanner_findings:
        covered = any(f.path == s.path and abs(f.line - s.line) <= 2 for f in llm_findings)
        if not covered:
            merged.append(s)
    return merged