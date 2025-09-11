#!/usr/bin/env python3
"""Simple CLI to chat with pydantic-ai using Anthropic."""
import asyncio
import os
import sys
from pydantic_ai import Agent
from pydantic_ai.models.anthropic import AnthropicModel

from .compactor import CompactorProcessor, CompactContext
from .tools import (bash, list_files, read_file, edit_file, multi_edit, search_files, find_files, write_file)
from .templating import jinja_env

MODEL_NAME = os.getenv("MODEL_NAME", "claude-3-5-sonnet-latest")
COMPACTOR_MODEL_NAME = os.getenv("COMPACTOR_MODEL_NAME", "claude-3-5-sonnet-latest")

api_key = os.getenv("ANTHROPIC_API_KEY")
if not api_key:
    sys.stderr.write("Please set the ANTHROPIC_API_KEY environment variable.\n")
    sys.exit(1)

class AgentContext(CompactContext):
    """Add your agent context here."""
    pass

SYSTEM_PROMPT = jinja_env.get_template('system-prompt.md.j2').render(cwd=os.getcwd())

agent = Agent(
    model=AnthropicModel(MODEL_NAME),
    system_prompt=SYSTEM_PROMPT,
    tools=[bash, list_files, read_file, edit_file, multi_edit, search_files, find_files, write_file],
    history_processors=[
        CompactorProcessor(
            model=COMPACTOR_MODEL_NAME,
        ).__call__,
    ],
    deps_type = AgentContext,
)

async def _main():
    ctx = AgentContext()
    await agent.to_cli(deps=ctx)


def main():
    """Run the CLI."""
    asyncio.run(_main())


if __name__ == "__main__":
    main()