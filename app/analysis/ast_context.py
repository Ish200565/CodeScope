import ast

from app.analysis.models import FunctionContext

MAX_FUNCTIONS_PER_FILE = 15
MAX_FUNC_LINES = 150


def _collect(tree: ast.AST) -> list[tuple[str, ast.AST]]:
    """Every function/method with a qualified name (Class.method, outer.inner)."""
    found: list[tuple[str, ast.AST]] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{prefix}{child.name}"
                found.append((qualname, child))
                visit(child, f"{qualname}.")
            elif isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            else:
                visit(child, prefix)

    visit(tree, "")
    return found


def extract_functions(source: str, changed_lines: list[int]) -> tuple[list[FunctionContext], list[int]]:
    """Map changed lines to their innermost enclosing function.

    Returns (functions, module_level_changes). Raises SyntaxError if the source can't be parsed.
    """
    tree = ast.parse(source)
    src_lines = source.splitlines()

    spans = []
    for qualname, node in _collect(tree):
        start = min([node.lineno] + [d.lineno for d in node.decorator_list])  # include decorators
        spans.append((qualname, start, node.end_lineno))

    grouped: dict[tuple[str, int, int], list[int]] = {}
    module_level: list[int] = []
    for line in sorted(set(changed_lines)):
        containing = [s for s in spans if s[1] <= line <= s[2]]
        if not containing:
            module_level.append(line)
            continue
        best = min(containing, key=lambda s: s[2] - s[1])     # innermost function
        grouped.setdefault(best, []).append(line)

    functions = []
    for (qualname, start, end), lines in sorted(grouped.items(), key=lambda kv: kv[0][1]):
        body = src_lines[start - 1 : end]
        if len(body) > MAX_FUNC_LINES:
            body = body[:MAX_FUNC_LINES] + ["# ... truncated ..."]
        functions.append(
            FunctionContext(
                name=qualname, start_line=start, end_line=end,
                changed_lines=lines, code="\n".join(body),
            )
        )
    return functions[:MAX_FUNCTIONS_PER_FILE], module_level