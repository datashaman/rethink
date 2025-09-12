"""Creates and configures the pydantic-ai Agent with Claude models and file system tools."""
import os
import sys
import platform
import subprocess
from datetime import datetime
from pathlib import Path
from pydantic_ai import Agent
from pydantic_ai.models.anthropic import AnthropicModel

from .compactor import CompactorProcessor, CompactContext
from .tools import (
    run_command, directory_tree, read, edit, multi_edit, grep, glob, write,
    think, todo_read, todo_write, notebook_read, notebook_edit, batch, content_replace
)
from .templating import jinja_env

MODEL_NAME = os.getenv("MODEL_NAME", "claude-3-5-sonnet-latest")
COMPACTOR_MODEL_NAME = os.getenv("COMPACTOR_MODEL_NAME", "claude-3-5-sonnet-latest")


class AgentContext(CompactContext):
    """Add your agent context here."""
    pass


def get_directory_tree(path: Path, max_depth: int = 3, current_depth: int = 0, max_chars: int = 5000) -> str:
    """Generate a directory tree structure."""
    if current_depth >= max_depth:
        return ""

    tree = ""
    items = []

    try:
        for item in sorted(path.iterdir()):
            if item.name.startswith('.'):
                continue
            if item.name in ['node_modules', '__pycache__', '.git', 'venv', '.venv']:
                continue

            indent = "  " * current_depth
            if item.is_dir():
                items.append(f"{indent}- {item.name}/")
                subtree = get_directory_tree(item, max_depth, current_depth + 1, max_chars - len(tree))
                if len(tree) + len(subtree) < max_chars:
                    items.append(subtree)
            else:
                items.append(f"{indent}- {item.name}")

            if len("\n".join(items)) > max_chars:
                items.append(f"{indent}... (truncated)")
                break
    except PermissionError:
        pass

    return "\n".join(items)


def get_git_info():
    """Get git repository information."""
    try:
        is_git = subprocess.run(['git', 'rev-parse', '--is-inside-work-tree'],
                              capture_output=True, text=True).returncode == 0

        if not is_git:
            return {
                'is_git_repo': 'No',
                'git_branch': 'N/A',
                'main_branch': 'N/A',
                'git_status': '(not a git repository)',
                'recent_commits': 'N/A'
            }

        branch = subprocess.run(['git', 'branch', '--show-current'],
                              capture_output=True, text=True).stdout.strip()

        status = subprocess.run(['git', 'status', '--short'],
                              capture_output=True, text=True).stdout.strip()
        if not status:
            status = '(clean)'

        commits = subprocess.run(['git', 'log', '--oneline', '-5'],
                               capture_output=True, text=True).stdout.strip()

        # Try to determine main branch
        main_branch = 'main'
        branches = subprocess.run(['git', 'branch', '-r'],
                                capture_output=True, text=True).stdout
        if 'origin/master' in branches:
            main_branch = 'master'

        return {
            'is_git_repo': 'Yes',
            'git_branch': branch or 'detached',
            'main_branch': main_branch,
            'git_status': status,
            'recent_commits': commits or '(no commits)'
        }
    except Exception:
        return {
            'is_git_repo': 'Unknown',
            'git_branch': 'Unknown',
            'main_branch': 'Unknown',
            'git_status': 'Unknown',
            'recent_commits': 'Unknown'
        }


def create_agent() -> Agent[AgentContext, str]:
    """Create and configure the pydantic-ai Agent."""
    # Check for API key
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        sys.stderr.write("Please set the ANTHROPIC_API_KEY environment variable.\n")
        sys.exit(1)

    # Get environment info
    cwd = os.getcwd()
    git_info = get_git_info()
    tree = get_directory_tree(Path(cwd))

    # Generate system prompt
    system_prompt = jinja_env.get_template('system-prompt.md.j2').render(
        app_name='Rethink CLI',
        feedback_url='https://github.com/datashaman/rethink/issues',
        cwd=cwd,
        is_git_repo=git_info['is_git_repo'],
        platform=platform.system().lower(),
        os_version=f"{platform.system()} {platform.release()}",
        today=datetime.now().strftime('%m/%d/%Y'),
        model_name=MODEL_NAME,
        directory_tree=tree,
        git_branch=git_info['git_branch'],
        main_branch=git_info['main_branch'],
        git_status=git_info['git_status'],
        recent_commits=git_info['recent_commits']
    )

    # Create and return the agent
    return Agent[AgentContext, str](
        model=AnthropicModel(MODEL_NAME),
        system_prompt=system_prompt,
        tools=[
            run_command, directory_tree, read, edit, multi_edit, grep, glob, write,
            think, todo_read, todo_write, notebook_read, notebook_edit, batch, content_replace
        ],
        history_processors=[
            CompactorProcessor[AgentContext](
                model=AnthropicModel(COMPACTOR_MODEL_NAME),
            ).__call__,
        ],
        deps_type=AgentContext,
    )
