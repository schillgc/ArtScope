from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from artscope.paths import repo_root


@dataclass
class Skill:
    name: str
    description: str
    allowed_tools: list[str] = field(default_factory=list)
    path: Path | None = None
    body: str = ""


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    raw, body = parts[1], parts[2]
    data: dict = {}
    lines = raw.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if ":" not in line:
            i += 1
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if value in (">", "|"):
            block: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith("  ") or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            data[key] = " ".join(b for b in block if b)
            continue
        if value.startswith("[") and value.endswith("]"):
            data[key] = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
        elif value.lower() in {"true", "false"}:
            data[key] = value.lower() == "true"
        else:
            data[key] = value.strip("'\"")
        i += 1
    return data, body


def discover_skills(root: Path | None = None) -> list[Skill]:
    if root is not None:
        base = root
    else:
        source = repo_root() / "skills"
        base = source if source.is_dir() else Path(__file__).resolve().parent / "_skills"
    skills: list[Skill] = []
    if not base.is_dir():
        return skills
    for path in sorted(base.glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        fm, body = _parse_frontmatter(text)
        tools = fm.get("allowed-tools", [])
        if isinstance(tools, str):
            tools = [t for t in re.split(r"[\s,]+", tools) if t]
        skills.append(
            Skill(
                name=fm.get("name") or path.parent.name,
                description=fm.get("description", ""),
                allowed_tools=tools if isinstance(tools, list) else [],
                path=path,
                body=body.strip(),
            )
        )
    return skills
