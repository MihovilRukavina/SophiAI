import pytest

from rag.chunking import STRATEGIES, h2, h3_ctx
from rag.index import POLICY_DIR

POLICIES = sorted(POLICY_DIR.glob("*.md"))

FIXTURE = """# Test Policy

Intro text that belongs to no numbered section.

## 1. First part

Intro of part one, before any subsection.

### 1.1 Sub a

Text a.

### 1.2 Sub b

Text b.

## 2. Second part

Text c.
"""


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_every_policy_file_gives_chunks_with_unique_ids(strategy):
    chunks = [chunk for path in POLICIES for chunk in STRATEGIES[strategy](path)]
    assert {chunk.source_file for chunk in chunks} == {path.name for path in POLICIES}
    assert len({chunk.chunk_id for chunk in chunks}) == len(chunks)


def test_h2_parses_ids_titles_and_keeps_subsections(tmp_path):
    path = tmp_path / "test-policy.md"
    path.write_text(FIXTURE)
    first, second = h2(path)
    assert (first.section_id, first.section_title, first.chunk_id) == (
        "1", "First part", "test-policy.md#1",
    )  # fmt: skip
    assert first.text.startswith("## 1. First part")
    assert "### 1.2 Sub b" in first.text and "Text b." in first.text
    assert "Text c." not in first.text
    assert (second.section_id, second.section_title, second.text) == (
        "2", "Second part", "## 2. Second part\n\nText c.",
    )  # fmt: skip


def test_h3_ctx_splits_subsections_and_adds_context(tmp_path):
    path = tmp_path / "test-policy.md"
    path.write_text(FIXTURE)
    ids = [chunk.section_id for chunk in h3_ctx(path)]
    assert ids == ["1", "1.1", "1.2", "2"]  # "1" is the intro, "2" has no subsections
    sub_b = h3_ctx(path)[2]
    assert sub_b.section_title == "Sub b"
    assert sub_b.text == "Test Policy\n## 1. First part\n### 1.2 Sub b\n\nText b."


def test_h3_ctx_never_loses_text_from_its_parent_section(tmp_path):
    fixture = tmp_path / "test-policy.md"
    fixture.write_text(FIXTURE)
    for path in [*POLICIES, fixture]:
        children = h3_ctx(path)
        for parent in h2(path):
            same_section = [
                c.text for c in children if c.section_id.split(".")[0] == parent.section_id
            ]
            for line in parent.text.splitlines():
                assert any(line in text for text in same_section), (parent.chunk_id, line)
