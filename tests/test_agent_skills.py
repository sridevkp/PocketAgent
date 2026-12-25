import asyncio
from pathlib import Path

from pocket_agent import Agent, Skill
from pocket_agent.llm import LLM


class ScriptedLLM(LLM):
    def __init__(self, responses: list[str]) -> None:
        self.responses = iter(responses)
        self.calls = []

    def generate_response(self, system_instruction, content):
        self.calls.append((system_instruction, [dict(message) for message in content]))
        return next(self.responses)


def create_skill(
    parent: Path,
    name: str,
    description: str,
    instructions: str,
) -> Skill:
    skill_path = parent / name
    skill_path.mkdir(parents=True)
    (skill_path / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n{instructions}",
        encoding="utf-8",
    )
    return Skill.load(skill_path)


def test_agent_works_without_registered_skills() -> None:
    llm = ScriptedLLM(['{"type":"output","output":"answer"}'])
    agent = Agent(llm)

    assert asyncio.run(agent.ainvoke("hello")) == "answer"
    assert "Active skill instructions" not in llm.calls[0][0]


def test_agent_works_when_no_skills_match_prompt(tmp_path: Path) -> None:
    skill = create_skill(
        tmp_path,
        "documentation",
        "Write API documentation.",
        "Document public functions.",
    )
    llm = ScriptedLLM(['{"type":"output","output":"answer"}'])
    agent = Agent(llm)
    agent.register_skill(skill.path)

    assert asyncio.run(agent.ainvoke("analyze Python performance")) == "answer"
    system_instruction = llm.calls[0][0]
    assert "`documentation`: Write API documentation." in system_instruction
    assert "Document public functions." not in system_instruction


def test_relevant_skill_is_automatically_activated(tmp_path: Path) -> None:
    skill = create_skill(
        tmp_path,
        "python-analysis",
        "Analyze Python code for performance bottlenecks.",
        "Measure expensive operations before optimizing.",
    )
    llm = ScriptedLLM(['{"type":"output","output":"analysis complete"}'])
    agent = Agent(llm)
    agent.register_skill(skill.path)

    result = asyncio.run(agent.ainvoke("Analyze Python performance"))

    assert result == "analysis complete"
    assert "Measure expensive operations before optimizing." in llm.calls[0][0]


def test_multiple_relevant_skills_activate_and_irrelevant_skill_stays_available(
    tmp_path: Path,
) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    create_skill(
        skills_dir,
        "python-performance",
        "Analyze Python performance issues.",
        "Profile the slow code path.",
    )
    create_skill(
        skills_dir,
        "performance-analysis",
        "Find runtime performance bottlenecks.",
        "Compare runtime costs before changing code.",
    )
    create_skill(
        skills_dir,
        "documentation",
        "Write API documentation.",
        "Document the public interface.",
    )
    llm = ScriptedLLM(['{"type":"output","output":"done"}'])
    agent = Agent(llm)
    agent.register_skills(skills_dir)

    asyncio.run(agent.ainvoke("Analyze Python performance"))

    system_instruction = llm.calls[0][0]
    assert "Profile the slow code path." in system_instruction
    assert "Compare runtime costs before changing code." in system_instruction
    assert "Document the public interface." not in system_instruction
    assert "`documentation`: Write API documentation." in system_instruction


def test_discovery_runs_once_for_an_invocation_with_tool_calls(tmp_path: Path) -> None:
    skill = create_skill(
        tmp_path,
        "python-analysis",
        "Analyze Python code.",
        "Inspect the code carefully.",
    )
    llm = ScriptedLLM([
        '{"type":"action","function":"echo","input":{"value":"observed"}}',
        '{"type":"output","output":"done"}',
    ])
    agent = Agent(llm)
    agent.register_skill(skill.path)

    def echo(value: str) -> str:
        return value

    agent.register_tool(echo)
    original_discover = agent.skills.discover
    discovery_queries = []

    def counted_discover(query: str):
        discovery_queries.append(query)
        return original_discover(query)

    agent.skills.discover = counted_discover

    assert asyncio.run(agent.ainvoke("Analyze Python")) == "done"
    assert discovery_queries == ["Analyze Python"]
    assert len(llm.calls) == 2


def test_explicit_active_skill_is_combined_with_discovery(tmp_path: Path) -> None:
    explicit = create_skill(
        tmp_path,
        "manual-review",
        "Review source code.",
        "Check review-specific requirements.",
    )
    automatic = create_skill(
        tmp_path,
        "python-analysis",
        "Analyze Python code.",
        "Inspect Python-specific behavior.",
    )
    llm = ScriptedLLM(['{"type":"output","output":"done"}'])
    agent = Agent(llm)
    agent.register_skill(explicit.path)
    agent.register_skill(automatic.path)

    asyncio.run(agent.ainvoke("Analyze Python", active_skills=["manual-review"]))

    system_instruction = llm.calls[0][0]
    assert "Check review-specific requirements." in system_instruction
    assert "Inspect Python-specific behavior." in system_instruction


def test_explicit_and_discovered_skill_is_not_injected_twice(tmp_path: Path) -> None:
    skill = create_skill(
        tmp_path,
        "python-analysis",
        "Analyze Python code.",
        "Only one copy of this instruction should be present.",
    )
    llm = ScriptedLLM(['{"type":"output","output":"done"}'])
    agent = Agent(llm)
    agent.register_skill(skill.path)

    asyncio.run(agent.ainvoke("Analyze Python", active_skills=[skill.name, skill]))

    assert llm.calls[0][0].count(
        "Only one copy of this instruction should be present."
    ) == 1


def test_active_skills_are_passed_to_context_manager(tmp_path: Path) -> None:
    skill = create_skill(
        tmp_path,
        "python-analysis",
        "Analyze Python code.",
        "Use this full instruction.",
    )
    llm = ScriptedLLM(['{"type":"output","output":"done"}'])
    agent = Agent(llm)
    agent.register_skill(skill.path)
    captured = {}
    original_build = agent.context_manager.build

    def capture_build(*, history, prompt, active_skills=None):
        captured["active_skills"] = list(active_skills or [])
        return original_build(history, prompt, active_skills)

    agent.context_manager.build = capture_build

    asyncio.run(agent.ainvoke("Analyze Python"))

    assert captured["active_skills"] == [skill]
    assert "Use this full instruction." in llm.calls[0][0]


def test_invalid_skill_does_not_prevent_answer(tmp_path: Path) -> None:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir()
    invalid_skill = skills_dir / "broken-skill"
    invalid_skill.mkdir()
    (invalid_skill / "SKILL.md").write_text(
        "---\nname: [malformed\ndescription: invalid\n---\n",
        encoding="utf-8",
    )
    llm = ScriptedLLM(['{"type":"output","output":"still answered"}'])
    agent = Agent(llm)

    assert agent.register_skills(skills_dir) == []
    assert asyncio.run(agent.ainvoke("Use the broken skill")) == "still answered"


def test_conversation_history_is_preserved_across_invocations() -> None:
    llm = ScriptedLLM([
        '{"type":"output","output":"first answer"}',
        '{"type":"output","output":"second answer"}',
    ])
    agent = Agent(llm)

    assert asyncio.run(agent.ainvoke("first question")) == "first answer"
    assert asyncio.run(agent.ainvoke("second question")) == "second answer"

    second_messages = llm.calls[1][1]
    assert second_messages[0] == {"role": "user", "content": "first question"}
    assert second_messages[1] == {"role": "assistant", "content": "first answer"}
    assert second_messages[2]["content"] == (
        '{"type": "user", "user": "second question"}'
    )
