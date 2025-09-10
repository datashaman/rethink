#!/usr/bin/env python3
"""Simple CLI to chat with pydantic-ai using Anthropic."""
import os
import sys
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from pydantic_ai import Agent
from pydantic_ai.models.anthropic import AnthropicModel
from tools import bash, list_files, read_file, edit_file, multi_edit, search_files, find_files, write_file

load_dotenv()

api_key = os.getenv("ANTHROPIC_API_KEY")
if not api_key:
    sys.stderr.write("Please set the ANTHROPIC_API_KEY environment variable.\n")
    sys.exit(1)

def main():
    console = Console()
    console.clear()
    console.rule("[bold red]Simple AI Chat CLI (PydanticAI + Anthropic)")
    cwd = os.getcwd()
    
    # Configure Anthropic model with pydantic-ai
    model = AnthropicModel('claude-3-5-sonnet-latest')
    
    system_prompt = (
        f"Welcome to the PydanticAI CLI! The current working directory is: {cwd}. "
        "You can use this path for file and tool operations. "
        "Whenever you reference the result of a tool call in your answer, you must explain or summarize the result for the user, as the user cannot see the raw tool output directly."
    )
    
    # Create agent with tools
    agent = Agent(
        model=model,
        system_prompt=system_prompt,
        tools=[bash, list_files, read_file, edit_file, multi_edit, search_files, find_files, write_file]
    )
    
    try:
        while True:
            try:
                prompt = Prompt.ask("[bold cyan]You[/]")
            except EOFError:
                console.print()
                break
            if not prompt or not prompt.strip():
                continue
            
            # Run the agent synchronously
            result = agent.run_sync(prompt)
            
            # Display the response
            console.print(Panel(str(result.output), title="[bold green]AI[/]", padding=(1, 2)))
            
    except KeyboardInterrupt:
        print("\nExiting.")

if __name__ == "__main__":
    main()