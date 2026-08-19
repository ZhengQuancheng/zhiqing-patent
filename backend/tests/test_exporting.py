import io
import zipfile
from pathlib import Path

from app.config import Settings, get_settings
from app.exporting import DocumentRenderer, build_export_zip
from app.schemas import ConversationCreateRequest
from app.store import ConversationStore


def test_markdown_renders_docx_and_export_contains_only_current_project(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATENT_DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    settings = Settings()
    store = ConversationStore(settings)
    conversation = store.create(ConversationCreateRequest(name="隔离导出测试"))
    other = store.create(ConversationCreateRequest(name="其他项目"))
    renderer = DocumentRenderer()
    markdown = "# 技术领域\n\n- 闭环控制\n\n| 参数 | 值 |\n| --- | --- |\n| 周期 | 10ms |"
    document = renderer.write(conversation, "技术交底书", "机器人控制方法", markdown)
    another_version = renderer.write(conversation, "技术交底书", "机器人控制方法", markdown)
    assert document.markdown_path != another_version.markdown_path
    assert document.docx_path != another_version.docx_path
    conversation = store.add_generated_document(conversation.id, document, markdown)
    assert conversation is not None

    other_marker = store.workspace(other.id) / "outputs/不应导出.txt"
    other_marker.write_text("secret", encoding="utf-8")
    payload, filename = build_export_zip(conversation)

    assert filename.endswith(".zip")
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = archive.namelist()
        assert any(name.endswith(".md") for name in names)
        assert any(name.endswith(".docx") for name in names)
        assert "成果清单.json" in names
        assert all("不应导出" not in name for name in names)
