# Pocket LLM Agent

Pocket Agent is a lightweight framework that turns any raw LLM (OpenAI, Gemini, Mistral, Cohere, etc.) into a tool-using reasoning agent.

Instead of just generating free-form text, Pocket Agent enforces a structured JSON protocol where the LLM can:

Plan: Describe the next step in natural language ({"type": "plan", ...})

Act: Call registered tools with structured inputs ({"type": "action", "function": "get_weather", "input": {...}})

Observe: Receive results back from tools ({"type": "observation", ...})

Respond: Produce user-facing output ({"type": "output", "output": "It is 32°C in Kolkata."})

This lets the LLM not only reason but also interact with your environment (APIs, databases, files, custom functions) safely and consistently.

## Features

- Unified LLM interface for multiple providers

- Plug-and-play backends:

  - OpenAI

  - Google Gemini

  - Mistral AI

  - Cohere AI

- Structured JSON messaging protocol for history & reasoning
- Lightweight, no heavy frameworks

- Extendable: add new tools or model providers easily
- MCP client support for both local stdio servers and remote SSE servers

## Skills

Skills provide reusable instructions and supporting resource paths. A skill is a
directory containing a `SKILL.md` file with YAML frontmatter:

```markdown
---
name: code-review
description: Review code for correctness, security, and maintainability.
---

# Code review

Inspect the change and report actionable findings.
```

Register and discover skills through an agent's registry:

```python
from pocket_agent import Agent

agent = Agent(llm=llm)
# Register one skill, or register all valid skills in the directory.
agent.register_skills("./skills/")
# Alternatively: agent.register_skill("./skills/code-review")

matches = agent.skills.discover("review Python code")
skill = agent.skills.get("code-review")
print(skill.description)
print(skill.instructions)
print(skill.resources)
```

Discovery uses keyword matching. Skills are not automatically activated, and
resource files are referenced by path without being loaded or executed.

The agent's `ContextManager` assembles base instructions, registered tool
definitions, skill metadata, optional active skill instructions, and the
conversation history before each LLM call. It can also be used directly:

```python
system_instruction, messages = agent.context_manager.build(
    history=agent.chat_history,
    prompt="Review this Python function",
    active_skills=["code-review"],
)
```

Active skill instructions are included only when explicitly requested. Unknown
active skill names are ignored with a warning.