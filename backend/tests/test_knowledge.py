from __future__ import annotations

import math
from dataclasses import dataclass

import pytest
from agno.knowledge.embedder.base import Embedder

from app.config import Settings
from app.knowledge import ProjectKnowledgeManager


@dataclass
class DeterministicEmbedder(Embedder):
    """Small local embedder so LanceDB tests never call an external service."""

    dimensions: int | None = 8

    def _embed(self, text: str) -> list[float]:
        assert self.dimensions is not None
        vector = [0.0] * self.dimensions
        for character in text:
            vector[ord(character) % self.dimensions] += 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def get_embedding(self, text: str) -> list[float]:
        return self._embed(text)

    def get_embedding_and_usage(self, text: str) -> tuple[list[float], None]:
        return self._embed(text), None

    async def async_get_embedding(self, text: str) -> list[float]:
        return self._embed(text)

    async def async_get_embedding_and_usage(self, text: str) -> tuple[list[float], None]:
        return self._embed(text), None


@pytest.mark.asyncio
async def test_lancedb_indexes_are_physically_isolated_and_removed(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("PATENT_DATA_DIR", str(tmp_path))
    settings = Settings(
        embedding_dimensions=8,
        retrieval_candidates=4,
        reranker_top_n=2,
    )
    manager = ProjectKnowledgeManager(
        settings=settings,
        embedder_factory=lambda _: DeterministicEmbedder(),
        reranker_factory=lambda _: None,
    )

    await manager.index_fragments(
        "11111111-1111-4111-8111-111111111111",
        "attachment-a",
        [{"name": "机械方案", "source_path": "a.txt", "text": "机器人关节闭环控制"}],
    )
    await manager.index_fragments(
        "22222222-2222-4222-8222-222222222222",
        "attachment-b",
        [{"name": "通信方案", "source_path": "b.txt", "text": "无线基站波束调度"}],
    )

    first_hits = manager.search("11111111-1111-4111-8111-111111111111", "机器人关节", limit=4)
    second_hits = manager.search("22222222-2222-4222-8222-222222222222", "无线基站", limit=4)
    first_db = tmp_path / "workspaces" / "11111111-1111-4111-8111-111111111111" / "knowledge" / "lancedb"
    second_db = tmp_path / "workspaces" / "22222222-2222-4222-8222-222222222222" / "knowledge" / "lancedb"

    assert [hit.name for hit in first_hits] == ["机械方案"]
    assert [hit.name for hit in second_hits] == ["通信方案"]
    assert first_db.is_dir()
    assert second_db.is_dir()
    assert first_db != second_db

    manager.clear("11111111-1111-4111-8111-111111111111")
    assert not first_db.parent.exists()
    assert second_db.is_dir()
