from dataclasses import dataclass

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError
from dataclasses import dataclass, field
from app.worker.exceptions import PermanentError


@dataclass
class ChangedFile:
    path: str
    status: str
    changed_lines: list[int]
    hunk_text: str
    diff_lines: list[int] = field(default_factory=list) 

def _flush(removed: list[str], added: list[tuple[str, int]], anchor: int, lines: set[int]) -> None:
    """Resolve one contiguous block of -/+ lines into meaningful new-side changed lines."""
    pool = [v for v in (r.rstrip() for r in removed) if v]
    real_added: list[int] = []
    for value, line_no in added:
        text = value.rstrip()
        if not text:
            continue                    # blank line added: not worth reviewing
        if text in pool:
            pool.remove(text)           # same text on both sides: whitespace / EOF-newline only
            continue
        real_added.append(line_no)
    lines.update(real_added)
    if pool and not real_added:         # genuine pure deletion: blame the line above it
        lines.add(max(anchor, 1))

def parse_diff(diff_text: str) -> list[ChangedFile]:
    """Python files touched by a unified diff, with new-side changed line numbers."""
    try:
        patch = PatchSet(diff_text)
    except UnidiffParseError as e:
        raise PermanentError(f"could not parse diff: {e}") from e

    result: list[ChangedFile] = []
    for pf in patch:
        if pf.is_removed_file or getattr(pf, "is_binary_file", False):
            continue
        if not pf.path.endswith(".py"):
            continue

        lines: set[int] = set()
        visible: set[int] = set()
        for hunk in pf:
            last = hunk.target_start - 1                 # last surviving new-side line seen
            removed: list[str] = []
            added: list[tuple[str, int]] = []
            for line in hunk:
                if line.line_type == "\\":               # "\ No newline at end of file" marker
                    continue
                if line.is_removed:
                    removed.append(line.value)
                elif line.is_added:
                    added.append((line.value, line.target_line_no))
                    visible.add(line.target_line_no)
                else:                                    # a context line closes the change block
                    visible.add(line.target_line_no)
                    _flush(removed, added, last, lines)
                    removed, added = [], []
                    last = line.target_line_no
            _flush(removed, added, last, lines)          # block at the end of the hunk

        if pf.is_added_file:
            status = "added"
        elif getattr(pf, "is_rename", False):
            status = "renamed"
        else:
            status = "modified"

        result.append(
            ChangedFile(pf.path, status, sorted(lines), "".join(str(h) for h in pf), sorted(visible))
        )
    return result