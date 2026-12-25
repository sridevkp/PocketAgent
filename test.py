import random, os
import asyncio
import sys
from dotenv import load_dotenv
from mcp.shared.exceptions import MCPError
load_dotenv()

from pocket_agent.llm import MistralLLM, GenaiLLM, CoherelLLM
from pocket_agent.agent import Agent
from tools import http_get
from pocket_agent.mcp_client import MCPClient


llm = GenaiLLM(os.getenv("GEMINI_API_KEY"))
# llm = MistralLLM(os.getenv("MISTRAL_API_KEY"))
# llm = CoherelLLM(api_key=os.getenv("COHERE_API_KEY"))
agent = Agent(llm=llm)

@agent.register_tool
def calculator(expression: str) -> int:
    """
    Evaluate a math expression and return the result.
    """
    return eval(expression)


@agent.register_tool
def get_temperature(place_name: str) -> int:
    """
    Returns atmosphere temperature in place.
    """
    return random.randrange(23,40)

agent.register_tool(http_get)

agent.register_skills("skills")

async def main():
    github_mcp = MCPClient()
    file_system_mcp = MCPClient()
    try:
        await file_system_mcp.connect_to_local_server("fs-server.py")
        agent.register_mcp(file_system_mcp)

        await github_mcp.connect_to_streamable_http_server(
            "https://api.githubcopilot.com/mcp/",
            bearer_token=os.getenv("GITHUB_MCP_TOKEN"),
        )
        agent.register_mcp(github_mcp)

        while True:
            prompt = input("> ").strip()
            if prompt:
                if prompt in ["thanks", "exit", "tq"]:
                    break
                output = await agent.ainvoke(prompt, True)
                print(f"@ {output}")
    finally:
        try:
            if github_mcp is not None: await github_mcp.close()
            if file_system_mcp is not None: await file_system_mcp.close()
        except Exception as exc:
            print(f"Error closing MCP connections: {exc}", file=sys.stderr)
            raise

        print("MCP connections closed.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except MCPError:
        raise SystemExit(1) from None
    except Exception as exc:
        print(f"Pocket Agent stopped: {exc}", file=sys.stderr)
        raise SystemExit(1) from None