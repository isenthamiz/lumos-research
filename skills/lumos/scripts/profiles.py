"""Research profiles: one Markdown file per kind of question, in skills/lumos/profiles/.

A file starts with frontmatter holding 'name' and 'description', then has three sections:
  ## Planning        read by the planner
  ## Evidence rules  sent to the workers and the reviewer
  ## Report          read by the report writer
"""

import re
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "profiles"
SECTIONS = ("Planning", "Evidence rules", "Report")


def names():
    return sorted(path.stem for path in DIR.glob("*.md"))


def load(name):
    """Return a profile's description and its three sections, keyed by heading."""
    if name not in names():
        raise ValueError(f"unknown profile {name!r}; available: {', '.join(names()) or 'none'}")
    text = (DIR / f"{name}.md").read_text(encoding="utf-8")
    header = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    description = re.search(r"^description:[ \t]*(\S.*)$", header[1], re.MULTILINE) if header else None
    if not description:
        raise ValueError(f"profile {name!r} needs a 'description' in its frontmatter")
    parts = re.split(r"^## +(.+?) *$", text[header.end():], flags=re.MULTILINE)
    sections = {heading: body.strip() for heading, body in zip(parts[1::2], parts[2::2])}
    missing = [s for s in SECTIONS if not sections.get(s)]
    if missing:
        raise ValueError(f"profile {name!r} has no text under: {', '.join(missing)}")
    return {"description": description[1].strip(), **{s: sections[s] for s in SECTIONS}}
