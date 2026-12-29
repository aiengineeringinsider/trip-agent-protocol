"""Layer 2: load skills in stages."""
from pathlib import Path

ROOT = Path(__file__).parent / "skills"


def _split(path):
    _, header, body = path.read_text().split("---", 2)
    meta = dict(line.split(": ", 1) for line in header.strip().splitlines())
    return meta, body.strip()


def catalog():
    """Stage 1: names and descriptions only."""
    metas = [_split(p)[0] for p in sorted(ROOT.glob("*/SKILL.md"))]
    return {m["name"]: m["description"] for m in metas}


def instructions(name):
    """Stage 2: the full SKILL.md body."""
    return _split(ROOT / name / "SKILL.md")[1]


def resource(name, relative):
    """Stage 3: one extra file, and only from inside the skill folder."""
    folder = (ROOT / name).resolve()
    path = (folder / relative).resolve()
    if not path.is_relative_to(folder):
        raise PermissionError(f"{relative} is outside the skill")
    if not path.is_file():
        raise FileNotFoundError(f"wrong arguments. Skill names: {', '.join(catalog())}. "
                                "The path starts inside the skill folder")
    return path.read_text()


if __name__ == "__main__":
    listing = "\n".join(f"{n}: {d}" for n, d in catalog().items())
    print(f"stage 1: {len(listing)} characters\n{listing}\n")
    print(f"stage 2: {len(instructions('travel-brief'))} characters")
    extra = resource("travel-brief", "references/note-format.md")
    print(f"stage 3: {len(extra)} characters")
