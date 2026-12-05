from pydantic import BaseModel


class FunctionContext(BaseModel):
    name: str                      # qualified: "UserStore.add"
    start_line: int
    end_line: int
    changed_lines: list[int]
    code: str


class FileContext(BaseModel):
    path: str
    status: str                    # added | modified | renamed
    functions: list[FunctionContext] = []
    module_level_changes: list[int] = []
    fallback_snippet: str | None = None   # raw diff hunks when AST isn't usable
    note: str | None = None               # why we fell back