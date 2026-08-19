import json
import stat
from pathlib import Path

import pytest

from app.config import Settings, _load_runtime_config, save_runtime_config
from app.schemas import RuntimeSettingsUpdate


def test_runtime_config_follows_custom_data_dir_and_preserves_secret(tmp_path: Path, monkeypatch) -> None:
    data_dir = tmp_path / "private-data"
    monkeypatch.setenv("PATENT_DATA_DIR", str(data_dir))
    settings = Settings(
        model_base_url="https://example.test/v1",
        model_id="test-model",
        model_api_key="environment-key",
    )

    save_runtime_config(
        settings,
        {
            "model_api_key": "saved-key",
            "embedding_api_key": None,
            "reranker_api_key": None,
        },
    )
    payload = _load_runtime_config()
    path = data_dir / "runtime-config.json"

    assert json.loads(path.read_text())["model_api_key"] == "saved-key"
    assert payload["model_id"] == "test-model"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    updated = settings.model_copy(update={"model_id": "next-model"})
    save_runtime_config(
        updated,
        {
            "model_api_key": None,
            "embedding_api_key": None,
            "reranker_api_key": None,
        },
    )
    assert _load_runtime_config()["model_api_key"] == "saved-key"


def test_runtime_settings_rejects_rerank_window_larger_than_retrieval() -> None:
    with pytest.raises(ValueError, match="重排保留数量不能大于初始召回数量"):
        RuntimeSettingsUpdate(
            model_base_url="https://chat.example.com/v1",
            model_id="chat-model",
            embedding_base_url="https://embedding.example.com/v1/embeddings",
            embedding_model_id="embedding-model",
            embedding_dimensions=1024,
            reranker_base_url="https://reranker.example.com/v1/rerank",
            reranker_model_id="reranker-model",
            retrieval_candidates=4,
            reranker_top_n=5,
            chunk_size=1400,
        )
