import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pocket_agent import Agent, ContextManager, SkillRegistry
from pocket_agent.llm import LLM
from pocket_agent.skill import Skill
from pocket_agent.tool import Tool


def create_skill(
    parent: Path,
    name: str,
    description: str,
    instructions: str,
) -> Skill:
    skill_path = parent / name
    skill_path.mkdir(parents=True)
    (skill_path / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{instructions}\n",
        encoding="utf-8",
    )
    return Skill.load(skill_path)


def make_tool(name: str, description: str, schema: dict) -> Tool:
    def function(value: str) -> str:
        return value

    return Tool(function, name=name, description=description, schema=schema)


def test_builds_context_without_registered_tools() -> None:
    context_manager = ContextManager("Base instructions.", {}, SkillRegistry())

    system_instruction, _ = context_manager.build([], "hello")

    assert "Base instructions." in system_instruction
    assert "No tools are currently registered." in system_instruction


def test_includes_multiple_tool_names_descriptions_and_schemas() -> None:
    tools = {
        "lookup": make_tool(
            "lookup",
            "Find a record.",
            {"type": "object", "properties": {"value": {"type": "string"}}},
        ),
        "save": make_tool(
            "save",
            "Save a record.",
            {"type": "object", "required": ["value"]},
        ),
    }
    context_manager = ContextManager("Base.", tools, SkillRegistry())

    system_instruction, _ = context_manager.build([], "hello")

    assert "Tool: lookup" in system_instruction
    assert "Find a record." in system_instruction
    assert '"properties"' in system_instruction
    assert "Tool: save" in system_instruction
    assert "Save a record." in system_instruction
    assert '"required"' in system_instruction


def test_includes_base_system_instructions() -> None:
    context_manager = ContextManager("Use concise responses.", {}, SkillRegistry())

    system_instruction, _ = context_manager.build([], "hello")

    assert "Use concise responses." in system_instruction


def test_includes_available_skill_metadata_but_not_instructions(tmp_path: Path) -> None:
    skills = SkillRegistry()
    skill = create_skill(
        tmp_path,
        "code-review",
        "Review Python code for defects.",
        "PRIVATE FULL REVIEW INSTRUCTIONS",
    )
    skills.register(skill.path)
    context_manager = ContextManager("Base.", {}, skills)

    system_instruction, _ = context_manager.build([], "review this")

    assert "`code-review`: Review Python code for defects." in system_instruction
    assert "PRIVATE FULL REVIEW INSTRUCTIONS" not in system_instruction


def test_includes_active_skill_instructions(tmp_path: Path) -> None:
    skills = SkillRegistry()
    skill = create_skill(
        tmp_path,
        "code-review",
        "Review Python code.",
        "Inspect each changed function for correctness.",
    )
    skills.register(skill.path)
    context_manager = ContextManager("Base.", {}, skills)

    system_instruction, _ = context_manager.build([], "review this", ["code-review"])

    assert "### Active skill instructions" in system_instruction
    assert "Inspect each changed function for correctness." in system_instruction
    assert "### Available skills" not in system_instruction


def test_includes_resource_references_for_active_skills(tmp_path: Path) -> None:
    skills = SkillRegistry()
    skill = create_skill(
        tmp_path,
        "code-review",
        "Review Python code.",
        "Inspect each changed function.",
    )
    reference = skill.path / "references" / "checklist.md"
    reference.parent.mkdir()
    reference.write_text("Do not inject this file's contents.", encoding="utf-8")
    skill = Skill.load(skill.path)
    skills.register(skill.path)
    context_manager = ContextManager("Base.", {}, skills)

    system_instruction, _ = context_manager.build([], "review", [skill])

    assert str(reference.resolve()) in system_instruction
    assert "Do not inject this file's contents." not in system_instruction


def test_unknown_active_skill_is_ignored_with_warning(caplog: pytest.LogCaptureFixture) -> None:
    context_manager = ContextManager("Base.", {}, SkillRegistry())

    system_instruction, _ = context_manager.build([], "hello", ["not-registered"])

    assert "Active skill instructions" not in system_instruction
    assert "Ignoring unknown active skill 'not-registered'." in caplog.text


def test_duplicate_active_skills_include_instructions_once(tmp_path: Path) -> None:
    skills = SkillRegistry()
    skill = create_skill(tmp_path, "code-review", "Review code.", "Review instructions.")
    skills.register(skill.path)
    context_manager = ContextManager("Base.", {}, skills)

    system_instruction, _ = context_manager.build(
        [],
        "review this",
        ["code-review", skill, "code-review"],
    )

    assert system_instruction.count("Review instructions.") == 1


def test_preserves_history_order_and_appends_serialized_prompt_once() -> None:
    context_manager = ContextManager("Base.", {}, SkillRegistry())
    history = [
        {"role": "user", "content": "first user"},
        {"role": "assistant", "content": "first response"},
        {"role": "user", "content": "second user"},
    ]

    _, messages = context_manager.build(history, "current prompt")

    assert messages[:3] == history
    assert messages[3] == {
        "role": "user",
        "content": json.dumps({"type": "user", "user": "current prompt"}),
    }
    assert sum(
        message["content"] == json.dumps(
            {"type": "user", "user": "current prompt"}
        )
        for message in messages
    ) == 1


def test_does_not_modify_original_history() -> None:
    context_manager = ContextManager("Base.", {}, SkillRegistry())
    history = [{"role": "assistant", "content": "previous"}]
    original = [message.copy() for message in history]

    context_manager.build(history, "current")

    assert history == original


def test_empty_history_is_supported() -> None:
    context_manager = ContextManager("Base.", {}, SkillRegistry())

    _, messages = context_manager.build([], "first prompt")

    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert json.loads(messages[0]["content"]) == {
        "type": "user",
        "user": "first prompt",
    }


class ScriptedLLM(LLM):
    def __init__(self, responses: list[str]) -> None:
        self.responses = iter(responses)
        self.calls = []

    def generate_response(self, system_instruction, content):
        self.calls.append((system_instruction, [dict(message) for message in content]))
        return next(self.responses)


def test_agent_tool_calling_still_works_with_context_manager() -> None:
    llm = ScriptedLLM([
        '{"type":"action","function":"echo","input":{"value":"hello"}}',
        '{"type":"output","output":"done"}',
    ])
    agent = Agent(llm)
    called = []

    def echo(value: str) -> str:
        called.append(value)
        return value

    agent.register_tool(echo)
    result = asyncio.run(agent.ainvoke("start"))

    assert result == "done"
    assert called == ["hello"]
    assert "Tool: echo" in llm.calls[0][0]
    assert len(llm.calls[1][1]) > len(llm.calls[0][1])


def test_mcp_tool_integration_still_works_with_context_manager() -> None:
    llm = ScriptedLLM([
        '{"type":"action","function":"remote_lookup","input":{"query":"hello"}}',
        '{"type":"output","output":"remote result"}',
    ])
    agent = Agent(llm)
    calls = []

    class FakeSession:
        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            return SimpleNamespace(content=[SimpleNamespace(text="found")])

    mcp_client = SimpleNamespace(
        tools=[
            SimpleNamespace(
                name="remote_lookup",
                description="Look up remote records.",
                input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
            )
        ],
        session=FakeSession(),
    )
    agent.register_mcp(mcp_client)

    result = asyncio.run(agent.ainvoke("look up hello"))

    assert result == "remote result"
    assert calls == [("remote_lookup", {"query": "hello"})]
    assert "Tool: remote_lookup" in llm.calls[0][0]
