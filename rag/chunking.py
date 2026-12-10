"""Chunking strategies for the sophiAI policy documents.

A strategy is a function from one Markdown policy file to a list of Chunks. The policies use
numbered headings ("## 2. Roaming outside the EU", "### 2.1 Not included in any plan"), so a
small regex is enough to find the sections, and every chunk can be cited as "file §2".
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

H2 = re.compile(r"^## (\d+)\. (.+)$", re.MULTILINE)
H3 = re.compile(r"^### (\d+\.\d+) (.+)$", re.MULTILINE)


@dataclass(frozen=True)
class Chunk:
    text: str
    source_file: str  # "roaming-policy.md"
    section_id: str  # "2" or "2.1"
    section_title: str

    @property
    def chunk_id(self) -> str:
        return f"{self.source_file}#{self.section_id}"


def sections(heading: re.Pattern, text: str) -> list[tuple[str, str, str]]:
    """(id, title, text from this heading up to the next one) for every matching heading."""
    matches = list(heading.finditer(text))
    ends = [match.start() for match in matches[1:]] + [len(text)]
    return [(m[1], m[2].strip(), text[m.start() : end].strip()) for m, end in zip(matches, ends)]


def h2(path: Path) -> list[Chunk]:
    """Baseline: one chunk per top-level section, with its subsections and heading line."""
    return [
        Chunk(body, path.name, section_id, title)
        for section_id, title, body in sections(H2, path.read_text())
    ]


def h3_ctx(path: Path) -> list[Chunk]:
    """Finer: one chunk per ### subsection, with the document title and the parent heading in
    front. The model reads only the first 128 tokens of a text and most h2 chunks are longer,
    so their later subsections were never embedded (see README "Retrieval")."""
    title = path.read_text().splitlines()[0].removeprefix("# ")  # "AdriaTel Roaming Policy"
    chunks = []
    for parent in h2(path):
        heading = parent.text.splitlines()[0]  # "## 2. Roaming outside the EU"
        first_sub = H3.search(parent.text)
        intro = parent.text[: first_sub.start() if first_sub else None].strip()
        if intro != heading:  # text outside any ### (or no ### at all) keeps its own chunk
            text = f"{title}\n{intro}"
            chunks.append(Chunk(text, path.name, parent.section_id, parent.section_title))
        for section_id, sub_title, body in sections(H3, parent.text):
            chunks.append(Chunk(f"{title}\n{heading}\n{body}", path.name, section_id, sub_title))
    return chunks


STRATEGIES: dict[str, Callable[[Path], list[Chunk]]] = {"h2": h2, "h3_ctx": h3_ctx}
