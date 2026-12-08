import difflib
import json
from pathlib import Path

CASES_DIR = Path(__file__).parent / "cases"

def _ensure_newline(text: str) -> str:
    return text if not text or text.endswith("\n") else text + "\n"

def make_diff(path: str, before: str, after: str) -> str:
    body = "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True),
            fromfile=f"a/{path}", tofile=f"b/{path}", n=3,
        )
    )
    return f"diff --git a/{path} b/{path}\n{body}"


def load_case(case_dir: Path) -> dict:
    meta = json.loads((case_dir / "expected.json").read_text())
    before = _ensure_newline((case_dir / "before.py").read_text())
    after = _ensure_newline((case_dir / "after.py").read_text())
    path = meta.get("path", "app.py")
    return {
        "id": case_dir.name, "path": path,
        "diff": make_diff(path, before, after),
        "source": after, "expected": meta["expected"],
    }


def load_all() -> list[dict]:
    return [load_case(d) for d in sorted(CASES_DIR.iterdir()) if d.is_dir()]