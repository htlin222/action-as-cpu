from dataclasses import dataclass
from pathlib import Path


@dataclass
class Lesson:
    code: str
    chapter: str
    title: str
    concept: str
    scenes: list[tuple[str, list[str], str]]


def lessons():
    result = []
    for path in sorted(Path("lessons").glob("*.txt")):
        blocks = path.read_text().strip().split("\n@")
        chapter = blocks[0].removeprefix("# ").strip()
        for section, block in enumerate(blocks[1:]):
            heading, *lines = block.strip().splitlines()
            number, heading = heading.split(" ", 1)
            if int(number) != section or len(lines) != 6:
                raise ValueError(f"{path}:{number} must have three diagram/narration pairs")
            title, concept = heading.split(" — ", 1)
            scenes = []
            for diagram, narration in zip(lines[::2], lines[1::2], strict=True):
                kind, *items = diagram.split("|")
                scenes.append((kind, items, narration))
            result.append(Lesson(f"{path.stem}-{number}", chapter, title, concept, scenes))
    pilot = Path("pilot.txt")
    if pilot.exists():
        requested = pilot.read_text().split()
        selection = [lesson for lesson in result if lesson.code in requested]
        if len(selection) != len(requested):
            raise ValueError("Unknown pilot lesson")
        return selection
    expected = [4, 8, 18, 13, 14, 10]
    actual = [sum(item.code.startswith(f"{chapter:02}-") for item in result)
              for chapter in range(1, 7)]
    if actual != expected:
        raise ValueError(f"Incorrect chapter lengths: {actual}, expected {expected}")
    return result
