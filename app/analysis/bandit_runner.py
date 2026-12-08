import json
import subprocess
import sys
import tempfile
from pathlib import Path


class BanditError(Exception):
    """Bandit could not produce a usable result (non-fatal for the pipeline)."""


def run_bandit(sources: dict[str, str], timeout: int = 60) -> dict[str, list[dict]]:
    """Scan {relative_path: source} with bandit. Returns {relative_path: [raw findings]}."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        written = 0
        for rel, text in sources.items():
            dest = (root / rel).resolve()
            if root not in dest.parents:        # path traversal guard
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
            written += 1
        if written == 0:
            return {}

        try:
            proc = subprocess.run(
                [sys.executable, "-m", "bandit", "-r", str(root), "-f", "json", "-q"],
                capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired as e:
            raise BanditError("bandit timed out") from e

        # bandit exits 1 when it FINDS issues; that is normal, not an error
        try:
            data = json.loads(proc.stdout)
        except ValueError as e:
            raise BanditError(f"no JSON from bandit (exit {proc.returncode}): {proc.stderr[:200]}") from e

        findings: dict[str, list[dict]] = {}
        for item in data.get("results", []):
            try:
                rel = Path(item["filename"]).resolve().relative_to(root).as_posix()
            except ValueError:
                continue
            findings.setdefault(rel, []).append(item)
        return findings