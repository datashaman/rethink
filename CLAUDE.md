# WARP.md

This file provides guidance to WARP (warp.dev) when working with code in this repository.

## Project Overview

This is a simple AI chat CLI application built with pydantic-ai, using Anthropic's Claude as the backend model. The application provides a command-line interface for interacting with an AI agent that has access to various file system and shell tools.

## Development Commands

### Setup and Dependencies
```bash
# Install dependencies
uv sync

# Set up environment variables
cp .env.example .env
# Edit .env to add your ANTHROPIC_API_KEY
```

### Running the Application
```bash
# Run the main CLI application
uv run rethink

# Run with direct Python execution
uv run python main.py
```

### Code Quality and Maintenance
```bash
# Run type checking (if mypy is available)
uvx mypy src

# Format code (if black/ruff is available) 
uvx ruff check --fix src
uvs ruff format src
```

## Architecture

### Core Components

1. **src/rethink/main.py** - Entry point that sets up the pydantic-ai Agent with Claude 3.5 Sonnet and provides a CLI interface
2. **src/rethink/tools.py** - Collection of tools that the AI agent can use to interact with the file system and shell

### Agent Architecture

The application uses pydantic-ai's Agent pattern with:
- **Model**: Anthropic Claude 3.5 Sonnet (`claude-3-5-sonnet-latest`)
- **Tools**: File system operations, shell commands, and text processing
- **Interface**: Synchronous CLI via `agent.to_cli_sync()`

### Available Tools

The AI agent has access to these tools defined in `tools.py`:

- `bash()` - Execute shell commands with timeout support
- `list_files()` - List directory contents with ignore patterns
- `read_file()` - Read file contents with line limits and offsets
- `edit_file()` - Replace text in files (single or all occurrences)
- `multi_edit()` - Perform multiple sequential edits atomically
- `search_files()` - Search file contents using ripgrep (rg)
- `find_files()` - Find files by glob patterns
- `write_file()` - Write content to files (overwrite mode)

### Tool Design Patterns

1. **Consistent Return Format**: All tools return dictionaries with success/error information
2. **Absolute Path Requirements**: File operations require absolute paths for safety
3. **Session Constraints**: Some tools (edit_file, write_file) require prior read_file calls in the same session
4. **Error Handling**: Comprehensive exception handling with user-friendly error messages
5. **Line-by-line Processing**: File reading includes line numbers (cat -n style) with configurable limits

## Environment Requirements

- **Python Version**: 3.13+ (specified in .python-version)
- **Package Manager**: uv (required for dependency management)
- **API Key**: ANTHROPIC_API_KEY environment variable must be set

## Development Notes

### File Operations Safety
- All file tools require absolute paths to prevent path traversal issues
- Multi-edit operations are atomic - all edits succeed or all fail
- File reading is limited to 2000 lines by default to prevent memory issues
- Lines longer than 2000 characters are automatically truncated

### Shell Command Execution
- Shell commands run with capture_output=True for security
- Timeout support prevents hanging processes
- Both stdout and stderr are captured and returned

### External Tool Dependencies
- `rg` (ripgrep) is required for search_files functionality
- Standard UNIX tools assumed available (find, etc.)

## Error Handling Patterns

Tools consistently return error information in this format:
- Success: `{"success": True, "other_data": ...}`
- Error: `{"error": "description of what went wrong"}`
- File operations: Include replacement counts or file lists as appropriate
