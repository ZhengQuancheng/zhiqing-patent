import pytest

from app.embedder import CompatibleEmbedder


def test_compatible_embedder_builds_openai_payload() -> None:
    embedder = CompatibleEmbedder(
        id="fixed-model",
        dimensions=3,
        base_url="https://embedding.example.com/v1/embeddings/",
    )
    assert embedder.endpoint == "https://embedding.example.com/v1/embeddings"
    assert embedder._payload("hello") == {
        "model": "fixed-model",
        "input": "hello",
        "encoding_format": "float",
    }


def test_compatible_embedder_supports_optional_dimensions() -> None:
    embedder = CompatibleEmbedder(
        id="variable-model",
        dimensions=3,
        base_url="https://embedding.example.com/v1/embeddings",
        send_dimensions=True,
    )
    assert embedder._payload(["one", "two"])["dimensions"] == 3


def test_compatible_embedder_orders_indexed_response() -> None:
    embedder = CompatibleEmbedder(
        id="embedding-model",
        dimensions=2,
        base_url="https://embedding.example.com/v1/embeddings",
    )
    vectors, usage = embedder._parse_response(
        {
            "data": [
                {"index": 1, "embedding": [0.3, 0.4]},
                {"index": 0, "embedding": [0.1, 0.2]},
            ],
            "usage": {"total_tokens": 4},
        },
        expected_count=2,
    )
    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
    assert usage == {"total_tokens": 4}


def test_compatible_embedder_rejects_wrong_dimension() -> None:
    embedder = CompatibleEmbedder(
        id="embedding-model",
        dimensions=3,
        base_url="https://embedding.example.com/v1/embeddings",
    )
    with pytest.raises(RuntimeError, match="预期 3 维向量"):
        embedder._parse_response(
            {"data": [{"index": 0, "embedding": [0.1, 0.2]}]},
            expected_count=1,
        )
