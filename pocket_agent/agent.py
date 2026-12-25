import logging
import json
from collections.abc import Iterable
from pathlib import Path

from .utils import extract_json_objects
from .tool import Tool
from .llm import LLM
from .skill import Skill
from .skill_registry import SkillRegistry
from .context import ContextManager


logger = logging.getLogger(__name__)


class Agent:
    def __init__(self, llm: LLM, context="You are a helpful assistant."):
        self.tools = {}
        self.mcp = {}
        self.llm = llm
        self.context = context
        self.chat_history: list[dict[str, str]] = []
        self.skills = SkillRegistry()
        self.context_manager = ContextManager(
            system_context=context,
            tool_registry=self.tools,
            skill_registry=self.skills,
        )

    def register_skill(self, path: str | Path) -> Skill:
        """Load and register one skill directory."""
        return self.skills.register(path)

    def register_skills(self, path: str | Path) -> list[Skill]:
        """Discover and register valid skill directories in a directory."""
        return self.skills.register_directory(path)

    def register_tool(self, func, description=None, schema=None):
        def wrapper(*args,**kargs):
            print(f"Running tool {func.__name__}")
            return func(*args,**kargs)

        self.tools[func.__name__] = Tool(
            wrapper,
            name=func.__name__,
            description=description or func.__doc__ or "No description available",
            schema=schema
        )
        return wrapper
    
    def register_mcp(self,mcp_client):
        self.mcp = mcp_client

        for tool in mcp_client.tools:
            name = tool.name

            async def mcp_tool_wrapper(_tool_name=name, **kwargs):
                print(f"Calling MCP tool {_tool_name} with {kwargs}")
                response = await mcp_client.session.call_tool(_tool_name, kwargs)
                return response.content[0].text if response.content else None

            self.tools[name] = Tool(
                mcp_tool_wrapper,
                name=name,
                description=tool.description,
                schema=tool.input_schema
            )


    async def ainvoke(
        self,
        prompt,
        debug=False,
        active_skills: Iterable[str | Skill] | str | Skill | None = None,
    ):
        if active_skills is None:
            requested_skills = []
        elif isinstance(active_skills, (str, Skill)):
            requested_skills = [active_skills]
        else:
            requested_skills = list(active_skills)

        try:
            discovered_skills = self.skills.discover(prompt)
        except Exception as exc:
            logger.warning(
                "Skill discovery failed; continuing without automatically activated skills: %s",
                exc,
            )
            discovered_skills = []

        active = []
        for skill in [*requested_skills, *discovered_skills]:
            if isinstance(skill, Skill) and not skill.instructions.strip():
                logger.warning(
                    "Skipping active skill %r because it has no instructions.",
                    skill.name,
                )
                continue
            active.append(skill)

        system_instruction, history = self.context_manager.build(
            history=self.chat_history,
            prompt=prompt,
            active_skills=active,
        )
        print(f"[DEBUG:52] system_instruction: {system_instruction}")

        while True:
            print(f"[DEBUG:54] history: {history}")
            
            try:
                response = self.llm.generate_response(
                    system_instruction=system_instruction,
                    content=history,
                )
                if debug : print(f"[DEBUG:57] {repr(response)}")

                steps = extract_json_objects(response)
                for step in steps:
                    history.append({"role": "user", "content": json.dumps(step)})
                    
                    if step.get("type") == "output":
                        output = step.get("output")
                        self.chat_history.extend([
                            {"role": "user", "content": prompt},
                            {"role": "assistant", "content": output},
                        ])
                        return output
                    
                    if step.get("type") == "action":
                        tool_name = step.get("function")
                        tool_input = step.get("input")

                        if tool_name not in self.tools:
                            logger.warning(
                                "The model requested unregistered tool %r; stopping this response.",
                                tool_name,
                            )
                            break

                        observation = {
                            "type": "observation",
                            "observation": await self.tools[tool_name].acall(tool_input)
                        }
                        if debug : print(f"[DEBUG:78] {observation}")
                        history.append({"role":"user", "content": json.dumps(observation)})
            except Exception as exc:
                logger.error(
                    "Agent request failed. Check the LLM provider, tool configuration, "
                    "and any connected MCP server. Error: %s",
                    exc,
                )
                print("Agent request failed. Check the application logs for details.")
                raise
                break

