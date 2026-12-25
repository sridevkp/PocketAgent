"""Build system instructions and messages for LLM requests."""

import json
import logging
from collections.abc import Iterable, Mapping, Sequence

from ..skill import Skill
from ..skill_registry import SkillRegistry
from ..system import SYSTEM_PROMPT_TEMPLATE
from ..tool import Tool


logger = logging.getLogger(__name__)


class ContextManager:
    """Construct model context from agent instructions, tools, skills, and chat."""

    def __init__(
        self,
        system_context: str,
        tool_registry: Mapping[str, Tool],
        skill_registry: SkillRegistry,
    ) -> None:
        self.system_context = system_context
        self.tool_registry = tool_registry
        self.skill_registry = skill_registry

    def build(
        self,
        history: Sequence[Mapping[str, str]],
        prompt: str,
        active_skills: Iterable[str | Skill] | str | Skill | None = None,
    ) -> tuple[str, list[dict[str, str]]]:
        """Build the system instruction and an independent message list.

        The current prompt follows the existing JSON-encoded user-message
        convention. Prior messages are copied without changing their order or
        contents.
        """
        active = self._resolve_active_skills(active_skills)
        active_names = {skill.name for skill in active}
        available = [
            skill for skill in self.skill_registry.list()
            if skill.name not in active_names
        ]

        tool_context = "\n\n".join(str(tool) for tool in self.tool_registry.values())
        if not tool_context:
            tool_context = "No tools are currently registered."

        context_sections = [self.system_context]
        if available:
            context_sections.append(
                "### Available skills\n"
                + "\n".join(
                    f"- `{skill.name}`: {skill.description}" for skill in available
                )
            )
        if active:
            context_sections.append(
                "### Active skill instructions\n"
                + "\n\n".join(
                    f"#### {skill.name}: {skill.description}\n"
                    f"{skill.instructions}"
                    + (
                        "\n\nResources:\n"
                        + "\n".join(f"- {resource}" for resource in skill.resources)
                        if skill.resources
                        else ""
                    )
                    for skill in active
                )
            )

        system_instruction = SYSTEM_PROMPT_TEMPLATE.format(
            context="\n\n".join(section for section in context_sections if section),
            tools=tool_context,
        )
        messages = [dict(message) for message in history]
        messages.append({
            "role": "user",
            "content": json.dumps({"type": "user", "user": prompt}),
        })
        return system_instruction, messages

    def _resolve_active_skills(
        self,
        active_skills: Iterable[str | Skill] | str | Skill | None,
    ) -> list[Skill]:
        if active_skills is None:
            candidates: Iterable[str | Skill] = ()
        elif isinstance(active_skills, (str, Skill)):
            candidates = (active_skills,)
        else:
            candidates = active_skills

        active = []
        seen_names = set()
        for candidate in candidates:
            if isinstance(candidate, Skill):
                skill = candidate
            elif isinstance(candidate, str):
                try:
                    skill = self.skill_registry.get(candidate)
                except KeyError:
                    logger.warning("Ignoring unknown active skill %r.", candidate)
                    continue
            else:
                raise TypeError("Active skills must be skill names or Skill objects.")

            if skill.name not in seen_names:
                active.append(skill)
                seen_names.add(skill.name)
        return active
