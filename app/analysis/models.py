from pydantic import BaseModel


class FunctionContext(BaseModel):
    name: str                      # qualified: "UserStore.add"
    start_line: int
    end_line: int
    changed_lines: list[int]
    code: str

class BanditFinding(BaseModel):
    line: int
    test_id: str                 # e.g. "B602"
    test_name: str
    severity: str                # LOW | MEDIUM | HIGH
    confidence: str
    message: str
    code: str
    cwe: int | None = None
    function: str | None = None  # enclosing changed function, if any
    on_changed_line: bool        # False = pre-existing line inside a changed function


class FileContext(BaseModel):
    path: str
    status: str                    # added | modified | renamed
    functions: list[FunctionContext] = []
    module_level_changes: list[int] = []
    fallback_snippet: str | None = None   # raw diff hunks when AST isn't usable
    note: str | None = None               # why we fell back
    bandit_findings: list[BanditFinding] = []
    diff_lines: list[int] = []

class ReviewContext(BaseModel):
    repo: str
    pr_number: int
    head_sha: str
    files: list[FileContext]
    bandit_error: str | None = None

    def summary(self) -> dict:
        """Compact version for step_runs.meta (no source code)."""
        return {
            "file_count": len(self.files),
            "function_count": sum(len(f.functions) for f in self.files),
            "bandit_findings": sum(len(f.bandit_findings) for f in self.files),
            "bandit_error": self.bandit_error,
            "files": [
                {
                    "path": f.path,
                    "status": f.status,
                    "functions": [fn.name for fn in f.functions],
                    "module_level_changes": len(f.module_level_changes),
                    "note": f.note,
                    "bandit": [
                        {"line": b.line, "id": b.test_id, "severity": b.severity}
                        for b in f.bandit_findings
                    ],
                }
                for f in self.files
            ],
        }