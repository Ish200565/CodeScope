from pydantic import BaseModel, Field

from app.review.schema import Category, Severity


class LLMFinding(BaseModel):
    """One problem found in the function under review."""

    line: int = Field(description="Line number exactly as shown in the numbered code")
    severity: Severity = Field(description="low, medium, high or critical")
    category: Category = Field(description="security, bug, style or performance")
    title: str = Field(description="Short title, at most 10 words")
    explanation: str = Field(description="Why this is a problem and how it could be exploited or fail. At most 3 sentences.")
    suggestion: str | None = Field(
        default=None,
        description="Corrected replacement code for the affected lines. Leave empty if unsure.",
    )


class FunctionReview(BaseModel):
    """Review result for one function. Use an empty list when there are no real problems."""

    findings: list[LLMFinding] = Field(default_factory=list)