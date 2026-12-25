from pathlib import Path

import pytest

from pocket_agent import Agent, DuplicateSkillError, Skill, SkillLoadError, SkillRegistry


def create_skill(
    parent: Path,
    name: str,
    description: str = "A useful skill.",
    instructions: str = "# Instructions\n\nDo the work.",
) -> Path:
    skill_path = parent / name
    skill_path.mkdir(parents=True)
    (skill_path / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{instructions}\n",
        encoding="utf-8",
    )
    return skill_path


def test_loads_valid_skill(tmp_path: Path) -> None:
    skill_path = create_skill(tmp_path, "code-review")

    skill = Skill.load(skill_path)

    assert skill.name == "code-review"
    assert skill.description == "A useful skill."
    assert skill.path == skill_path.resolve()


def test_extracts_yaml_metadata_and_markdown_instructions(tmp_path: Path) -> None:
    skill_path = create_skill(
        tmp_path,
        "code-review",
        description="Review code for bugs and security.",
        instructions="# Review\n\nLook for correctness and security issues.",
    )

    skill = Skill.load(skill_path)

    assert skill.description == "Review code for bugs and security."
    assert skill.instructions == (
        "# Review\n\nLook for correctness and security issues.\n"
    )


def test_missing_skill_markdown_raises_error(tmp_path: Path) -> None:
    skill_path = tmp_path / "code-review"
    skill_path.mkdir()

    with pytest.raises(SkillLoadError, match="missing SKILL.md"):
        Skill.load(skill_path)


def test_invalid_yaml_frontmatter_raises_error(tmp_path: Path) -> None:
    skill_path = tmp_path / "code-review"
    skill_path.mkdir()
    (skill_path / "SKILL.md").write_text(
        "---\nname: [unclosed\ndescription: broken\n---\n",
        encoding="utf-8",
    )

    with pytest.raises(SkillLoadError, match="Invalid YAML"):
        Skill.load(skill_path)


@pytest.mark.parametrize(
    "metadata",
    [
        "description: Missing name",
        "name: code-review",
    ],
)
def test_missing_required_metadata_raises_error(
    tmp_path: Path,
    metadata: str,
) -> None:
    skill_path = tmp_path / "code-review"
    skill_path.mkdir()
    (skill_path / "SKILL.md").write_text(f"---\n{metadata}\n---\n", encoding="utf-8")

    with pytest.raises(SkillLoadError, match="requires a non-empty"):
        Skill.load(skill_path)


def test_skill_name_must_match_directory_name(tmp_path: Path) -> None:
    skill_path = create_skill(tmp_path, "folder-name")
    (skill_path / "SKILL.md").write_text(
        "---\nname: other-name\ndescription: A skill.\n---\n",
        encoding="utf-8",
    )

    with pytest.raises(SkillLoadError, match="must match its directory name"):
        Skill.load(skill_path)


def test_register_directory_registers_multiple_skills(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    create_skill(skills_dir, "code-review")
    create_skill(skills_dir, "web-research")
    registry = SkillRegistry()

    registered = registry.register_directory(skills_dir)

    assert [skill.name for skill in registered] == ["code-review", "web-research"]
    assert [skill.name for skill in registry.list()] == ["code-review", "web-research"]


def test_get_returns_skill_by_name(tmp_path: Path) -> None:
    skill_path = create_skill(tmp_path, "code-review")
    registry = SkillRegistry()
    registered = registry.register(skill_path)

    assert registry.get("code-review") is registered


def test_discover_matches_keywords_and_ranks_results(tmp_path: Path) -> None:
    create_skill(tmp_path, "code-review", "Review Python code for security.")
    create_skill(tmp_path, "web-research", "Research reliable web sources.")
    registry = SkillRegistry()
    registry.register_directory(tmp_path)

    matches = registry.discover("review Python code")

    assert [skill.name for skill in matches] == ["code-review"]


def test_duplicate_registration_raises_error(tmp_path: Path) -> None:
    skill_path = create_skill(tmp_path, "code-review")
    registry = SkillRegistry()
    registry.register(skill_path)

    with pytest.raises(DuplicateSkillError, match="already registered"):
        registry.register(skill_path)


def test_unregister_removes_and_returns_skill(tmp_path: Path) -> None:
    skill_path = create_skill(tmp_path, "code-review")
    registry = SkillRegistry()
    registered = registry.register(skill_path)

    assert registry.unregister("code-review") is registered
    assert registry.list() == []


def test_resources_expose_paths_without_loading_contents(tmp_path: Path) -> None:
    skill_path = create_skill(tmp_path, "code-review")
    reference = skill_path / "references" / "checklist.md"
    script = skill_path / "scripts" / "analyze.py"
    reference.parent.mkdir()
    script.parent.mkdir()
    reference.write_text("Checklist details", encoding="utf-8")
    script.write_text("print('not executed')", encoding="utf-8")

    skill = Skill.load(skill_path)

    assert set(skill.resources) == {
        reference.resolve().parent,
        reference.resolve(),
        script.resolve().parent,
        script.resolve(),
    }


def test_agent_registers_single_and_multiple_skills(tmp_path: Path) -> None:
    create_skill(tmp_path, "code-review")
    skills_dir = tmp_path / "more-skills"
    skills_dir.mkdir()
    create_skill(skills_dir, "web-research")
    agent = Agent(llm=object())

    single = agent.register_skill(tmp_path / "code-review")
    multiple = agent.register_skills(skills_dir)

    assert agent.skills.get("code-review") is single
    assert [skill.name for skill in multiple] == ["web-research"]
    assert agent.skills.get("web-research") is multiple[0]
