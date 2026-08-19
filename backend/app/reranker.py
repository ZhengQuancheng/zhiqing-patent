from __future__ import annotations

import math
from typing import Any

import httpx
from agno.knowledge.document import Document
from agno.knowledge.reranker.base import Reranker
from pydantic import Field


class CompatibleReranker(Reranker):
    """Reranker adapter accepting common results/data response variants."""

    model: str = Field(min_length=1)
    base_url: str = Field(min_length=8)
    api_key: str | None = Field(default=None, exclude=True, repr=False)
    top_n: int | None = Field(default=None, gt=0)
    timeout: float = Field(default=45.0, gt=0)

    @property
    def endpoint(self) -> str:
        return self.base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _payload(self, query: str, documents: list[Document]) -> dict[str, Any]:
        if not query.strip():
            raise ValueError("Reranker 查询不能为空")
        return {
            "model": self.model,
            "query": query,
            "documents": [document.content for document in documents],
            "top_n": min(self.top_n or len(documents), len(documents)),
            "return_documents": False,
        }

    def _parse_response(self, body: Any, documents: list[Document]) -> list[Document]:
        if not isinstance(body, dict):
            raise RuntimeError("Reranker 返回值不是 JSON 对象")
        results = body.get("results", body.get("data"))
        if not isinstance(results, list) or not results:
            raise RuntimeError("Reranker 返回值缺少 results 或 data 数组")

        ranked: list[tuple[Document, float]] = []
        seen_indices: set[int] = set()
        for item in results:
            if not isinstance(item, dict):
                raise RuntimeError("Reranker 结果项不是 JSON 对象")
            index = item.get("index", item.get("document_index"))
            score = item.get("relevance_score", item.get("score"))
            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(documents):
                raise RuntimeError("Reranker 返回了无效的文档索引")
            if index in seen_indices:
                raise RuntimeError("Reranker 返回了重复的文档索引")
            if (
                isinstance(score, bool)
                or not isinstance(score, (int, float))
                or not math.isfinite(float(score))
            ):
                raise RuntimeError("Reranker 返回了无效的相关性分数")
            seen_indices.add(index)
            documents[index].reranking_score = float(score)
            ranked.append((documents[index], float(score)))
        ranked.sort(key=lambda item: item[1], reverse=True)
        return [document for document, _ in ranked]

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_error:
            raise RuntimeError(f"Reranker 服务返回 HTTP {response.status_code}")

    def rerank(self, query: str, documents: list[Document]) -> list[Document]:
        if not documents:
            return []
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(
                self.endpoint,
                headers=self._headers(),
                json=self._payload(query, documents),
            )
        self._raise_for_status(response)
        try:
            body = response.json()
        except ValueError as exc:
            raise RuntimeError("Reranker 返回值不是有效 JSON") from exc
        return self._parse_response(body, documents)

    async def arerank(self, query: str, documents: list[Document]) -> list[Document]:
        if not documents:
            return []
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(
                self.endpoint,
                headers=self._headers(),
                json=self._payload(query, documents),
            )
        self._raise_for_status(response)
        try:
            body = response.json()
        except ValueError as exc:
            raise RuntimeError("Reranker 返回值不是有效 JSON") from exc
        return self._parse_response(body, documents)
