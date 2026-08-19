from __future__ import annotations

import json
import shutil
import threading
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from agno.knowledge.embedder.base import Embedder
from agno.knowledge.knowledge import Knowledge
from agno.knowledge.reader.text_reader import TextReader
from agno.knowledge.reranker.base import Reranker
from agno.vectordb.lancedb import LanceDb

from app.config import Settings, get_settings
from app.embedder import CompatibleEmbedder
from app.reranker import CompatibleReranker
from app.schemas import KnowledgeSearchHit

EmbedderFactory = Callable[[Settings], Embedder]
RerankerFactory = Callable[[Settings], Reranker | None]


def _compatible_embedder(settings: Settings) -> Embedder:
    return CompatibleEmbedder(
        id=settings.embedding_model_id,
        dimensions=settings.embedding_dimensions,
        api_key=settings.embedding_api_key,
        base_url=settings.embedding_base_url,
        enable_batch=True,
        batch_size=32,
        send_dimensions=settings.embedding_send_dimensions,
    )


def _compatible_reranker(settings: Settings) -> Reranker:
    return CompatibleReranker(
        model=settings.reranker_model_id,
        api_key=settings.reranker_api_key,
        base_url=settings.reranker_base_url,
        top_n=settings.reranker_top_n,
    )


class ProjectKnowledgeManager:
    """Create one physically isolated LanceDB corpus per patent project."""

    def __init__(
        self,
        settings: Settings | None = None,
        embedder_factory: EmbedderFactory = _compatible_embedder,
        reranker_factory: RerankerFactory = _compatible_reranker,
    ) -> None:
        self.settings = settings or get_settings()
        self._embedder_factory = embedder_factory
        self._reranker_factory = reranker_factory
        self._cache: dict[str, Knowledge] = {}
        self._lock = threading.RLock()

    def _workspace(self, conversation_id: str) -> Path:
        return self.settings.workspaces_dir / conversation_id

    def _knowledge_dir(self, conversation_id: str) -> Path:
        return self._workspace(conversation_id) / "knowledge"

    def _sources_dir(self, conversation_id: str) -> Path:
        return self._workspace(conversation_id) / "sources"

    def configure(self, settings: Settings) -> None:
        """Apply provider changes without dropping compatible on-disk indexes."""
        with self._lock:
            self.settings = settings
            self._cache.clear()

    def get(self, conversation_id: str) -> Knowledge:
        with self._lock:
            cached = self._cache.get(conversation_id)
            if cached is not None:
                return cached
            root = self._knowledge_dir(conversation_id)
            root.mkdir(parents=True, exist_ok=True)
            vector_db = LanceDb(
                uri=str(root / "lancedb"),
                table_name="patent_documents",
                embedder=self._embedder_factory(self.settings),
                reranker=self._reranker_factory(self.settings),
            )
            knowledge = Knowledge(
                name=f"patent-project-{conversation_id}",
                description="当前专利项目独享的资料知识库",
                vector_db=vector_db,
                max_results=self.settings.retrieval_candidates,
            )
            self._cache[conversation_id] = knowledge
            return knowledge

    async def index_fragments(
        self,
        conversation_id: str,
        attachment_id: str,
        fragments: list[dict[str, str]],
    ) -> int:
        knowledge = self.get(conversation_id)
        inserted = 0
        reader = TextReader(chunk_size=self.settings.chunk_size)
        for index, fragment in enumerate(fragments):
            text = fragment.get("text", "").strip()
            if not text:
                continue
            source_path = fragment.get("source_path", fragment.get("name", "资料"))
            await knowledge.ainsert(
                name=f"{attachment_id}:{index}:{fragment.get('name', '资料')}",
                description=f"专利项目材料：{source_path}",
                text_content=text,
                metadata={
                    "attachment_id": attachment_id,
                    "source_name": fragment.get("name", "资料"),
                    "source_path": source_path,
                    "fragment": index,
                },
                reader=reader,
                upsert=True,
            )
            inserted += 1
        return inserted

    def search(self, conversation_id: str, query: str, limit: int = 8) -> list[KnowledgeSearchHit]:
        documents = self.get(conversation_id).search(
            query=query,
            max_results=max(limit, self.settings.retrieval_candidates),
        )
        results: list[KnowledgeSearchHit] = []
        for document in documents[:limit]:
            metadata = document.meta_data or {}
            content = (document.content or "").strip()
            results.append(
                KnowledgeSearchHit(
                    name=str(metadata.get("source_name") or document.name or "资料"),
                    excerpt=content[:1800],
                    score=document.reranking_score,
                    source_path=str(metadata.get("source_path") or "") or None,
                )
            )
        return results

    async def rebuild(self, conversation_id: str) -> int:
        self.clear(conversation_id)
        total = 0
        source_root = self._sources_dir(conversation_id)
        for manifest_path in sorted(source_root.glob("*.json")):
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                fragments = manifest.get("fragments", [])
                attachment_id = str(manifest["attachment_id"])
            except (OSError, KeyError, json.JSONDecodeError, TypeError):
                continue
            if isinstance(fragments, list):
                total += await self.index_fragments(conversation_id, attachment_id, fragments)
        return total

    def clear(self, conversation_id: str) -> None:
        with self._lock:
            knowledge = self._cache.pop(conversation_id, None)
            if knowledge is not None and knowledge.vector_db is not None:
                with suppress(Exception):
                    knowledge.vector_db.drop()
            root = self._knowledge_dir(conversation_id)
            if root.is_dir():
                shutil.rmtree(root)


knowledge_manager = ProjectKnowledgeManager()
