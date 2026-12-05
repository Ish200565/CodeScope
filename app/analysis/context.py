from collections.abc import Callable

from app.analysis.ast_context import extract_functions
from app.analysis.diff_parser import parse_diff
from app.analysis.models import FileContext

MAX_FILES = 30
MAX_FILE_BYTES = 200_000
MAX_SNIPPET_CHARS = 4000


def build_contexts(diff_text: str, read_file: Callable[[str], str | None]) -> list[FileContext]:
    """Pure function: no GitHub, no database. `read_file(path)` returns the file at head."""
    contexts: list[FileContext] = []
    for cf in parse_diff(diff_text)[:MAX_FILES]:
        ctx = FileContext(path=cf.path, status=cf.status)
        snippet = cf.hunk_text[:MAX_SNIPPET_CHARS]
        source = read_file(cf.path)

        if source is None:
            ctx.note, ctx.fallback_snippet = "file not found at head commit", snippet
        elif len(source.encode()) > MAX_FILE_BYTES:
            ctx.note, ctx.fallback_snippet = "file too large, using diff hunks only", snippet
        else:
            try:
                ctx.functions, ctx.module_level_changes = extract_functions(source, cf.changed_lines)
            except SyntaxError:
                ctx.note, ctx.fallback_snippet = "syntax error, using diff hunks only", snippet
        contexts.append(ctx)
    return contexts


def summarize_contexts(contexts: list[FileContext]) -> dict:
    """Compact summary for step_runs.meta (no source code)."""
    return {
        "file_count": len(contexts),
        "function_count": sum(len(c.functions) for c in contexts),
        "files": [
            {
                "path": c.path,
                "status": c.status,
                "functions": [f.name for f in c.functions],
                "module_level_changes": len(c.module_level_changes),
                "note": c.note,
            }
            for c in contexts
        ],
    }