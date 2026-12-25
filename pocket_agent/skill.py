"""Skill metadata and instruction loading."""

from dataclasses import dataclass
from pathlib import Path
import re

import yaml


_FRONTMATTER_PATTERN = re.compile(
    r"\A---[ \t]*\r?\n(?P<metadata>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)",
    re.DOTALL,
)


class SkillError(ValueError):
    """Base error for invalid skill directories or metadata."""


class SkillLoadError(SkillError):
    """Raised when a skill directory cannot be loaded."""


@dataclass(frozen=True)
class Skill:
    """Instructions and metadata for a skill directory.

    Resource paths are resolved paths within the skill directory. Resource
    contents are not read while loading the skill.
    """

    name: str
    description: str
    path: Path
    instructions: str
    resources: tuple[Path, ...]

    @classmethod
    def load(cls, path: str | Path) -> "Skill":
        """Load a skill from a directory containing a ``SKILL.md`` file."""
        requested_path = Path(path).expanduser()
        expected_name = requested_path.name

        try:
            skill_path = requested_path.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise SkillLoadError(f"Skill directory does not exist: {path}") from exc

        if not skill_path.is_dir():
            raise SkillLoadError(f"Skill path is not a directory: {skill_path}")

        skill_file = skill_path / "SKILL.md"
        if not skill_file.is_file():
            raise SkillLoadError(f"Skill directory is missing SKILL.md: {skill_path}")

        try:
            resolved_skill_file = skill_file.resolve(strict=True)
            resolved_skill_file.relative_to(skill_path)
        except (OSError, ValueError) as exc:
            raise SkillLoadError(
                f"SKILL.md must be a file inside its skill directory: {skill_path}"
            ) from exc

        try:
            contents = resolved_skill_file.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise SkillLoadError(f"Could not read {resolved_skill_file}: {exc}") from exc

        match = _FRONTMATTER_PATTERN.match(contents)
        if match is None:
            raise SkillLoadError(
                f"{resolved_skill_file} must start with YAML frontmatter delimited by '---'."
            )

        try:
            metadata = yaml.safe_load(match.group("metadata"))
        except yaml.YAMLError as exc:
            raise SkillLoadError(f"Invalid YAML frontmatter in {resolved_skill_file}: {exc}") from exc

        if not isinstance(metadata, dict):
            raise SkillLoadError(
                f"YAML frontmatter in {resolved_skill_file} must contain a mapping."
            )

        name = metadata.get("name")
        description = metadata.get("description")
        if not isinstance(name, str) or not name.strip():
            raise SkillLoadError(
                f"Skill metadata in {resolved_skill_file} requires a non-empty 'name'."
            )
        if not isinstance(description, str) or not description.strip():
            raise SkillLoadError(
                f"Skill metadata in {resolved_skill_file} requires a non-empty 'description'."
            )

        name = name.strip()
        if name != expected_name:
            raise SkillLoadError(
                f"Skill metadata name {name!r} must match its directory name "
                f"{expected_name!r}."
            )

        instructions = contents[match.end():].lstrip("\r\n")
        resources = cls._find_resources(skill_path, resolved_skill_file)
        return cls(
            name=name,
            description=description.strip(),
            path=skill_path,
            instructions=instructions,
            resources=resources,
        )

    @staticmethod
    def _find_resources(skill_path: Path, skill_file: Path) -> tuple[Path, ...]:
        resources = []
        for candidate in sorted(skill_path.rglob("*")):
            try:
                resolved = candidate.resolve(strict=True)
                resolved.relative_to(skill_path)
            except (OSError, RuntimeError, ValueError):
                continue
            if resolved != skill_file:
                resources.append(resolved)
        return tuple(resources)
