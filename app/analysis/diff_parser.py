from dataclasses import dataclass

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from app.worker.exceptions import PermanentError


@dataclass
class ChangedFile:
    path: str
    status: str
    changed_lines: list[int]
    hunk_text: str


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
        for hunk in pf:
            last = hunk.target_start - 1       # last surviving new-side line seen
            pending_deletion = None            # where a pure deletion happened, if any
            for line in hunk:
                if line.is_removed:
                    if pending_deletion is None:
                        pending_deletion = max(last, 1)
                elif line.is_added:
                    lines.add(line.target_line_no)
                    last = line.target_line_no
                    pending_deletion = None    # a replacement: the added lines mark the spot
                else:                          # context line ends any change block
                    if pending_deletion is not None:
                        lines.add(pending_deletion)
                        pending_deletion = None
                    last = line.target_line_no
            if pending_deletion is not None:   # deletion at the very end of a hunk
                lines.add(pending_deletion)

        if pf.is_added_file:
            status = "added"
        elif getattr(pf, "is_rename", False):
            status = "renamed"
        else:
            status = "modified"

        result.append(ChangedFile(pf.path, status, sorted(lines), "".join(str(h) for h in pf)))
    return result