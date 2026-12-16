"""Skills: instructions for one job each, kept as SKILL.md files so they can be edited without touching code.

A skill is the system prompt for its call. The part between the --- lines describes it and is not sent.
"""

from functools import lru_cache
from pathlib import Path


@lru_cache
def load_skill(name: str) -> str:
    text = (Path(__file__).parent / name / "SKILL.md").read_text(encoding="utf-8")
    _, _, body = text.removeprefix("---\n").partition("\n---\n")
    if not body.strip():
        raise ValueError(f"The skill {name} needs a description between --- lines, followed by its instructions")
    return body.strip()
