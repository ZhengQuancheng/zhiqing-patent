from pathlib import Path

from app.config import Settings
from app.schemas import ConversationCreateRequest, PatentContextPatch
from app.store import ConversationStore


def test_projects_are_independent_and_delete_removes_workspace(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("PATENT_DATA_DIR", str(tmp_path / "data"))
    store = ConversationStore(Settings())

    first = store.create(ConversationCreateRequest(name="机器人控制"))
    second = store.create(ConversationCreateRequest(name="图像检测"))
    store.patch_context(
        first.id,
        PatentContextPatch(
            technical_field="机器人控制",
            confirmed_facts=["关节由闭环控制器驱动"],
        ),
    )

    loaded_first = store.get(first.id)
    loaded_second = store.get(second.id)
    assert loaded_first is not None
    assert loaded_second is not None
    assert loaded_first.patent_context.technical_field == "机器人控制"
    assert loaded_second.patent_context.technical_field == "待确认"

    first_workspace = store.workspace(first.id, create=False)
    second_workspace = store.workspace(second.id, create=False)
    assert first_workspace.is_dir()
    assert second_workspace.is_dir()

    assert store.delete(first.id) is True
    assert not first_workspace.exists()
    assert second_workspace.is_dir()
    assert store.get(second.id) is not None


def test_rejects_non_uuid_project_paths(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PATENT_DATA_DIR", str(tmp_path / "data"))
    store = ConversationStore(Settings())

    try:
        store.workspace("../../outside")
    except ValueError as exc:
        assert "项目 ID" in str(exc)
    else:
        raise AssertionError("路径穿越项目 ID 应被拒绝")
