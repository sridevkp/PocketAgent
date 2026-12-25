"""Registration and keyword discovery for skills."""

import logging
from pathlib import Path
import re

from .skill import Skill, SkillError, SkillLoadError


logger = logging.getLogger(__name__)


class DuplicateSkillError(SkillError):
    """Raised when a skill name is already registered."""


class SkillRegistry:
    """Store skills and provide basic keyword-based discovery."""

    def __init__(self) -> None:
        self._skills: dict[str, Skill] = {}

    def register(self, path: str | Path) -> Skill:
        """Load and register one skill directory."""
        skill = Skill.load(path)
        if skill.name in self._skills:
            raise DuplicateSkillError(f"A skill named {skill.name!r} is already registered.")
        self._skills[skill.name] = skill
        return skill

    def register_directory(self, path: str | Path) -> list[Skill]:
        """Register valid skill directories directly inside ``path``.

        Invalid skill directories are skipped with a warning. Duplicate names
        raise an error and do not partially register the discovered batch.
        """
        skills_path = Path(path).expanduser()
        try:
            skills_path = skills_path.resolve(strict=True)
        except OSError as exc:
            raise SkillLoadError(f"Skills directory does not exist: {path}") from exc

        if not skills_path.is_dir():
            raise SkillLoadError(f"Skills path is not a directory: {skills_path}")

        discovered = []
        names = set(self._skills)
        for child in sorted(skills_path.iterdir()):
            if child.is_symlink() or not child.is_dir():
                continue
            try:
                skill = Skill.load(child)
            except SkillError as exc:
                logger.warning("Skipping invalid skill directory %s: %s", child, exc)
                continue

            if skill.name in names:
                raise DuplicateSkillError(
                    f"A skill named {skill.name!r} is already registered."
                )
            names.add(skill.name)
            discovered.append(skill)

        self._skills.update((skill.name, skill) for skill in discovered)
        return discovered

    def get(self, name: str) -> Skill:
        """Return a skill by name."""
        try:
            return self._skills[name]
        except KeyError as exc:
            raise KeyError(f"No skill named {name!r} is registered.") from exc

    def list(self) -> list[Skill]:
        """Return the registered skills in registration order."""
        return list(self._skills.values())

    def discover(self, query: str) -> list[Skill]:
        """Rank skills by the number of query keywords in name and description."""
        keywords = tuple(dict.fromkeys(re.findall(r"\w+", query.casefold())))
        if not keywords:
            return []

        ranked = []
        for order, skill in enumerate(self._skills.values()):
            skill_words = set(
                re.findall(r"\w+", f"{skill.name} {skill.description}".casefold())
            )
            score = sum(keyword in skill_words for keyword in keywords)
            if score:
                ranked.append((-score, order, skill))

        ranked.sort(key=lambda result: (result[0], result[1]))
        return [skill for _, _, skill in ranked]

    def unregister(self, name: str) -> Skill:
        """Remove and return a registered skill."""
        try:
            return self._skills.pop(name)
        except KeyError as exc:
            raise KeyError(f"No skill named {name!r} is registered.") from exc
