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
