import pytest
from agno.knowledge.document import Document

from app.reranker import CompatibleReranker


def test_reranker_accepts_results_and_sorts_scores() -> None:
    reranker = CompatibleReranker(
        model="reranker-model",
        base_url="https://reranker.example.com/v1/rerank/",
    )
    documents = [Document(content="first"), Document(content="second")]
    ranked = reranker._parse_response(
        {
            "results": [
                {"index": 0, "relevance_score": 0.2},
                {"index": 1, "relevance_score": 0.9},
            ]
        },
        documents,
    )
    assert reranker.endpoint == "https://reranker.example.com/v1/rerank"
    assert [document.content for document in ranked] == ["second", "first"]
    assert ranked[0].reranking_score == 0.9


def test_reranker_accepts_data_score_variant() -> None:
    reranker = CompatibleReranker(
        model="reranker-model",
        base_url="https://reranker.example.com/v1/rerank",
    )
    ranked = reranker._parse_response(
        {"data": [{"document_index": 0, "score": 0.75}]},
        [Document(content="first")],
    )
    assert ranked[0].reranking_score == 0.75


def test_reranker_rejects_invalid_indices() -> None:
    reranker = CompatibleReranker(
        model="reranker-model",
        base_url="https://reranker.example.com/v1/rerank",
    )
    with pytest.raises(RuntimeError, match="无效的文档索引"):
        reranker._parse_response(
            {"results": [{"index": 3, "relevance_score": 0.5}]},
            [Document(content="only")],
        )
