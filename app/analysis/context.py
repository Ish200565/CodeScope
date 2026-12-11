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
        ctx = FileContext(path=cf.path, status=cf.status, diff_lines=cf.diff_lines)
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

