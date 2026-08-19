import json
import os
import socket
import subprocess
from pathlib import Path

import pytest
from agno.run import RunContext

from app.config import Settings
from app.schemas import ConversationCreateRequest
from app.store import ConversationStore
from app.tools import (
    PatentWorkspaceTools,
    _external_skill_resource_path,
    _external_skills_dir,
    _skill_resource_path,
)


def test_skill_resource_loader_reads_nested_prompt() -> None:
    path = _skill_resource_path("prompts/disclosure/intake.md")
    assert path.name == "intake.md"
    assert "disclosure" in path.parts
    assert path.read_text(encoding="utf-8").strip()


@pytest.mark.parametrize(
    "relative_path",
    ["../README.md", "/etc/passwd", ".git/config", "docs/thanks.jpg"],
)
def test_skill_resource_loader_rejects_unsafe_or_binary_paths(relative_path: str) -> None:
    with pytest.raises(ValueError):
        _skill_resource_path(relative_path)


def test_skill_resource_loader_stays_inside_vendored_skill() -> None:
    skill_file = _skill_resource_path("SKILL.md")
    assert skill_file.is_relative_to(Path(__file__).parents[1] / "skills" / "patent-disclosure-skill")


def _project_tools(tmp_path: Path, monkeypatch) -> tuple[PatentWorkspaceTools, RunContext, Path]:
    monkeypatch.setenv("PATENT_DATA_DIR", str(tmp_path / "data"))
    settings = Settings()
    project_store = ConversationStore(settings)
    conversation = project_store.create(ConversationCreateRequest(name="外部 Skill 测试"))
    monkeypatch.setattr("app.tools.store", project_store)
    monkeypatch.setattr("app.materials.get_settings", lambda: settings)
    context = RunContext(run_id="test-run", session_id=conversation.id)
    return PatentWorkspaceTools(), context, project_store.workspace(conversation.id)


def test_sensitive_tools_require_native_confirmation() -> None:
    toolkit = PatentWorkspaceTools()

    assert toolkit.functions["download_external_skill"].requires_confirmation is True
    assert toolkit.functions["run_workspace_bash"].requires_confirmation is True


def test_workspace_bash_uses_project_cwd_and_removes_secret_environment(tmp_path: Path, monkeypatch) -> None:
    toolkit, context, project_workspace = _project_tools(tmp_path, monkeypatch)
    monkeypatch.setenv("SUPER_SECRET_TOKEN", "must-not-leak")

    result = toolkit.run_workspace_bash(
        context,
        'printf \'%s|%s\' "$PWD" "${SUPER_SECRET_TOKEN-unset}"',
        timeout_seconds=10,
    )

    assert result == f"OK\n{project_workspace}|unset"


def test_external_skill_resources_are_project_scoped_and_reject_symlinks(tmp_path: Path, monkeypatch) -> None:
    _toolkit, context, project_workspace = _project_tools(tmp_path, monkeypatch)
    skill_root = _external_skills_dir(context.session_id) / "demo-skill"
    (skill_root / "scripts").mkdir(parents=True)
    (skill_root / "SKILL.md").write_text("# demo", encoding="utf-8")
    (skill_root / "scripts" / "install.sh").write_text("echo ok", encoding="utf-8")

    assert _external_skill_resource_path(context.session_id, "demo-skill", "SKILL.md").read_text() == "# demo"
    assert _external_skill_resource_path(
        context.session_id, "demo-skill", "scripts/install.sh"
    ).is_relative_to(project_workspace)
    with pytest.raises(ValueError):
        _external_skill_resource_path(context.session_id, "demo-skill", "../secret.txt")

    outside = tmp_path / "outside.md"
    outside.write_text("secret", encoding="utf-8")
    (skill_root / "references").mkdir()
    os.symlink(outside, skill_root / "references" / "outside.md")
    with pytest.raises(ValueError, match="符号链接"):
        _external_skill_resource_path(context.session_id, "demo-skill", "references/outside.md")


def test_download_external_skill_loads_only_selected_subdirectory(tmp_path: Path, monkeypatch) -> None:
    toolkit, context, project_workspace = _project_tools(tmp_path, monkeypatch)
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda _host, port: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", port))
        ],
    )

    def fake_clone(command, **_kwargs):
        checkout = Path(command[-1])
        selected = checkout / "skills" / "demo"
        selected.mkdir(parents=True)
        (selected / "SKILL.md").write_text("---\nname: demo\n---\n", encoding="utf-8")
        (checkout / "unrelated.txt").write_text("do not copy", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("app.tools.subprocess.run", fake_clone)

    result = json.loads(
        toolkit.download_external_skill(
            context,
            "https://github.com/example/skills.git",
            skill_name="demo",
            skill_subdirectory="skills/demo",
        )
    )

    destination = project_workspace / "external-skills" / "demo"
    assert result["scope"] == "current-project"
    assert (destination / "SKILL.md").is_file()
    assert not (destination / "unrelated.txt").exists()
