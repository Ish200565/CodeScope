from typing import Literal

from pydantic import BaseModel

Severity = Literal["low", "medium", "high", "critical"]
Category = Literal["security", "bug", "style", "performance"]
SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


class Finding(BaseModel):
    path: str
    line: int
    severity: Severity
    category: Category
    title: str
    explanation: str
    suggestion: str | None = None          # replacement code, if the reviewer has one
    rule_id: str | None = None             # e.g. "B602"
    source: Literal["bandit", "llm"] = "llm"
    function: str | None = None
    on_changed_line: bool = True

    @property
    def is_blocking(self) -> bool:
        return self.on_changed_line and SEVERITY_RANK[self.severity] >= SEVERITY_RANK["high"]