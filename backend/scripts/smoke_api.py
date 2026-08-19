"""Run an in-process API smoke test without contacting the language model."""

from __future__ import annotations

import asyncio
import math
import os
import tempfile
from dataclasses import dataclass

import httpx
from agno.knowledge.embedder.base import Embedder


@dataclass
class SmokeEmbedder(Embedder):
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


async def main() -> None:
    with tempfile.TemporaryDirectory(prefix="patent-agent-smoke-") as data_dir:
        os.environ["PATENT_DATA_DIR"] = data_dir
        # Import only after the isolated data directory has been selected.
        from app.knowledge import knowledge_manager
        from app.main import app

        # Exercise real LanceDB storage without contacting an external model provider.
        knowledge_manager._embedder_factory = lambda _: SmokeEmbedder()
        knowledge_manager._reranker_factory = lambda _: None
        knowledge_manager.configure(knowledge_manager.settings.model_copy(update={"embedding_dimensions": 8}))

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            health = await client.get("/api/health")
            settings = await client.get("/api/settings")
            project = await client.post("/api/conversations", json={"name": "API 冒烟测试"})
            project.raise_for_status()
            project_id = project.json()["id"]
            uploaded = await client.post(
                f"/api/conversations/{project_id}/attachments",
                files={
                    "files": (
                        "memo.txt",
                        "机器人关节采用闭环控制并设置位置传感器".encode(),
                        "text/plain",
                    )
                },
            )
            searched = await client.post(
                f"/api/conversations/{project_id}/search",
                json={"query": "机器人闭环控制", "limit": 5},
            )
            deleted = await client.delete(f"/api/conversations/{project_id}")

        health.raise_for_status()
        settings.raise_for_status()
        assert settings.json()["vector_db"] == "LanceDB"
        assert settings.json()["embedding_model_id"] == "BAAI/bge-m3"
        assert settings.json()["reranker_model_id"] == "BAAI/bge-reranker-v2-m3"
        uploaded.raise_for_status()
        searched.raise_for_status()
        assert searched.json(), "索引后未检索到任何资料"
        assert deleted.status_code == 204
        print(
            {
                "health": health.json()["status"],
                "vector_db": settings.json()["vector_db"],
                "indexed": uploaded.json()["attachments"][0]["indexed_chunks"],
                "hits": len(searched.json()),
                "deleted": deleted.status_code,
            }
        )


if __name__ == "__main__":
    asyncio.run(main())
