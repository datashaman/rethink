#!/usr/bin/env python3
"""Simple CLI to chat with pydantic-ai using Anthropic."""
import asyncio

from .agent import create_agent, AgentContext
from pydantic_ai import Agent


async def _main():
    """Run the agent CLI interface."""
    agent: Agent[AgentContext, str] = create_agent()
    ctx = AgentContext()
    await agent.to_cli(deps=ctx)


def main():
    """Run the CLI."""
    asyncio.run(_main())


if __name__ == "__main__":
    main()