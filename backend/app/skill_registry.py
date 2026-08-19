from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agno.skills import LocalSkills, Skills

from app.config import Settings, get_settings


@dataclass(frozen=True)
class RegisteredSkill:
    name: str
    path: Path
    source: str


class SkillRegistry:
    """Discover skills while only injecting the ones selected for this Agent."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def discover(self) -> list[RegisteredSkill]:
        roots = [
            (self.settings.skills_dir, "project"),
            (Path.home() / ".agents" / "skills", "global"),
        ]
        skills: list[RegisteredSkill] = []
        for root, source in roots:
            if not root.is_dir():
                continue
            for instruction in sorted(root.glob("*/SKILL.md")):
                skills.append(RegisteredSkill(instruction.parent.name, instruction.parent, source))
        return skills

    def require(self, name: str) -> RegisteredSkill:
        skill = next((item for item in self.discover() if item.name == name), None)
        if skill is None:
            raise RuntimeError(f"缺少必需 Skill：{name}")
        return skill

    def agno_skills(self, names: list[str]) -> Skills:
        selected = [self.require(name) for name in names]
        project_parents = sorted({skill.path.parent for skill in selected})
        return Skills(loaders=[LocalSkills(str(parent), validate=False) for parent in project_parents])

    def public_capabilities(self) -> list[str]:
        discovered = {skill.name for skill in self.discover()}
        capabilities = ["patent-disclosure-skill"]
        if "pdf" in discovered:
            capabilities.append("pdf")
        if "word-document-processor" in discovered:
            capabilities.append("docx")
        capabilities.extend(
            [
                "pptx-parser",
                "xlsx-parser",
                "zip-project",
                "git-public-repository",
                "external-skill-with-approval",
                "workspace-bash-with-approval",
            ]
        )
        return capabilities


skill_registry = SkillRegistry()
