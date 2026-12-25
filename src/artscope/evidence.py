from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class EvidenceBundle:
    """Writes a reproducible run bundle with a sha256 hash chain."""

    def __init__(self, root: Path, run_id: str):
        self.dir = Path(root) / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self._chain: list[dict[str, Any]] = []
        self._prev = "0" * 64

    def write_json(self, name: str, obj: Any) -> Path:
        p = self.dir / name
        p.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")
        self._record(p)
        return p

    def write_text(self, name: str, text: str) -> Path:
        p = self.dir / name
        p.write_text(text, encoding="utf-8")
        self._record(p)
        return p

    def _record(self, path: Path) -> None:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        chained = hashlib.sha256((self._prev + digest).encode()).hexdigest()
        self._chain.append(
            {"file": path.name, "sha256": digest, "chain": chained}
        )
        self._prev = chained

    def finalize(self, meta: dict[str, Any]) -> Path:
        manifest = {
            "run_id": self.dir.name,
            "created_at": utc_now(),
            "artifacts": self._chain,
            "meta": meta,
        }
        p = self.dir / "manifest.json"
        p.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
        return p


def verify_bundle(bundle_dir: Path) -> dict[str, Any]:
    """Verify the sha256 hash chain recorded in a run's ``manifest.json``."""
    root = Path(bundle_dir)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return {
            "valid": False,
            "run_id": root.name,
            "checked": 0,
            "issues": [f"manifest.json not found in {root}"],
        }
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "valid": False,
            "run_id": root.name,
            "checked": 0,
            "issues": [f"manifest.json unreadable: {exc}"],
        }

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list):
        return {
            "valid": False,
            "run_id": str(manifest.get("run_id") or root.name),
            "checked": 0,
            "issues": ["manifest.json missing artifacts list"],
        }

    issues: list[str] = []
    prev = "0" * 64
    for idx, entry in enumerate(artifacts):
        if not isinstance(entry, dict):
            issues.append(f"artifact[{idx}] is not an object")
            continue
        name = str(entry.get("file") or "")
        expected_sha = str(entry.get("sha256") or "")
        expected_chain = str(entry.get("chain") or "")
        artifact_path = root / name
        if not name or not artifact_path.is_file():
            issues.append(f"missing artifact file: {name or f'[{idx}]'}")
            continue
        if artifact_path.resolve().parent != root.resolve():
            issues.append(f"artifact path escapes bundle directory: {name}")
            continue
        actual_sha = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        if actual_sha != expected_sha:
            issues.append(f"sha256 mismatch for {name}")
        actual_chain = hashlib.sha256((prev + actual_sha).encode()).hexdigest()
        if actual_chain != expected_chain:
            issues.append(f"hash chain mismatch at {name}")
        prev = actual_chain

    return {
        "valid": not issues,
        "run_id": str(manifest.get("run_id") or root.name),
        "created_at": str(manifest.get("created_at") or ""),
        "checked": len(artifacts),
        "head_chain": prev if artifacts else "",
        "issues": issues,
    }
