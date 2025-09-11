# CRUSH.md - Development Guide for Rethink CLI

## Build/Run Commands
```bash
# Install dependencies
uv sync

# Run the main CLI application
uv run rethink
# OR
uv run python -m rethink.main

# Run with specific Python version
uv run --python 3.13 rethink
```

## Code Quality Commands
```bash
# Type checking (if mypy available)
uvx mypy src

# Linting and formatting
uvx ruff check --fix src
uvx ruff format src
```

## Code Style Guidelines

### Imports
- Standard library imports first, then third-party, then local imports
- Use absolute imports from package root: `from .tools import run_command`
- Group related imports together

### Types and Annotations
- Use type hints for all function parameters and return values
- Use `Optional[Type]` for nullable parameters
- Use `dict` return types for tool functions with success/error patterns

### Naming Conventions
- Functions: snake_case (`run_command`, `directory_tree`)
- Classes: PascalCase (`AgentContext`, `CompactorProcessor`)
- Constants: UPPER_SNAKE_CASE (`MODEL_NAME`, `ALLOWED_DIR`)
- Private functions: prefix with underscore (`_main`)

### Error Handling
- Tools return `{"error": "description"}` for failures
- Tools return `{"success": True, ...}` for success with additional data
- Use try/except blocks with specific exception handling
- Log warnings for security violations: `logger.warning(f"...")`

### Security
- Always validate paths with `is_path_safe()` for file operations
- Use absolute paths for all file operations
- Sanitize shell commands and use proper escaping