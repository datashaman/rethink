"""File system and shell tools for the AI agent to interact with the environment."""
import subprocess
import glob as glob_module
import shlex
import os
from pathlib import Path
from typing import Optional, Any
from concurrent.futures import ThreadPoolExecutor, as_completed
from pydantic_ai import RunContext
from pydantic_ai.direct import model_request_sync
from pydantic_ai.messages import ModelRequest
from .templating import jinja_env
from .logging import logger

# Get the allowed working directory
ALLOWED_DIR = Path.cwd()

def is_path_safe(path: str) -> bool:
    """Check if a path is within the allowed directory."""
    try:
        resolved_path = Path(path).resolve()
        return resolved_path.is_relative_to(ALLOWED_DIR)
    except Exception:
        return False

def run_command(
    ctx: RunContext,
    command: str,
    cwd: str,
    shell_type: Optional[str] = None,
    use_login_shell: bool = True
) -> dict:
    """
    Execute bash commands securely with optional timeout and proper directory verification.
    Ensures safe handling of shell operations while capturing output efficiently.
    
    Args:
        command: The shell command to execute.
        cwd: Working directory where the command should be executed.
        shell_type: Type of shell to use (e.g., bash, zsh). Defaults to system default.
        use_login_shell: Whether to use a login shell (default: True).
    
    Returns:
        dict: Contains 'stdout', 'stderr', 'returncode', and execution details.
    """
    # Validate working directory
    if not os.path.isabs(cwd):
        return {"error": "cwd must be an absolute path"}
    
    if not is_path_safe(cwd):
        logger.warning(f"Command execution outside allowed directory blocked: {cwd}")
        return {"error": f"Working directory is outside the allowed directory: {ALLOWED_DIR}"}
    
    if not os.path.exists(cwd):
        return {"error": f"Working directory does not exist: {cwd}"}
    
    # Block dangerous commands
    dangerous_patterns = [
        'rm -rf /', 'rm -fr /', 'dd if=/dev/zero', 'mkfs.',
        ':(){ :|:& };:', '> /dev/sda', 'wget -O - | sh',
        'curl -s | bash', 'chmod -R 777 /', 'chown -R',
        'sudo passwd', 'sudo rm', 'sudo chmod', 'sudo chown'
    ]
    
    command_lower = command.lower()
    for pattern in dangerous_patterns:
        if pattern.lower() in command_lower:
            logger.warning(f"Dangerous command pattern detected and blocked: {command}")
            return {
                "stdout": "",
                "stderr": f"Error: Dangerous command pattern detected: {pattern}",
                "returncode": -1
            }
    
    # Check for malicious commands using the template
    logger.info(f"Checking command for safety: {command}")
    template = jinja_env.get_template('malicious-script-detection.md.j2')
    prompt = template.render() + f"\n\nCommand to analyze: {command}"
    
    model_response = model_request_sync(
        'anthropic:claude-3-5-haiku-latest',
        [ModelRequest.user_text_prompt(prompt)]
    )
    
    # Check if the first part is a TextPart with content
    first_part = model_response.parts[0]
    from pydantic_ai.messages import TextPart
    if isinstance(first_part, TextPart):
        prefix = first_part.content.strip()
    else:
        # Handle non-TextPart responses (ToolCallPart, etc.)
        logger.warning(f"Unexpected response type: {type(first_part)}")
        prefix = "unknown_response"
    logger.info(f"Command prefix detected: {prefix}")
    
    if prefix == "command_injection_detected":
        logger.warning(f"Command injection detected and blocked: {command}")
        return {
            "stdout": "",
            "stderr": f"Error: Command injection detected in: {command}",
            "returncode": -1
        }
    
    logger.info(f"Command passed safety check, executing in {cwd}: {command}")
    
    # Determine shell to use
    if shell_type:
        shell_executable = shell_type
    else:
        # Default to bash if available, otherwise sh
        shell_executable = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"
    
    # Build shell command
    if use_login_shell:
        shell_cmd = [shell_executable, "-l", "-c", command]
    else:
        shell_cmd = [shell_executable, "-c", command]
    
    # Execute command with default timeout of 120 seconds
    try:
        proc = subprocess.run(
            shell_cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=120,  # 120 seconds default timeout
            env=os.environ.copy()
        )
        
        # Truncate output if too long (30000 characters max)
        stdout = proc.stdout
        stderr = proc.stderr
        if len(stdout) > 30000:
            stdout = stdout[:30000] + "\n... [Output truncated]"
        if len(stderr) > 30000:
            stderr = stderr[:30000] + "\n... [Error output truncated]"
        
        return {
            "stdout": stdout,
            "stderr": stderr,
            "returncode": proc.returncode,
            "cwd": cwd
        }
    
    except subprocess.TimeoutExpired as e:
        stdout = e.stdout or '' if hasattr(e, 'stdout') else ''
        stderr = e.stderr or 'Process timed out after 120 seconds' if hasattr(e, 'stderr') else 'Process timed out after 120 seconds'
        
        if isinstance(stdout, bytes):
            stdout = stdout.decode('utf-8', errors='replace')
        if isinstance(stderr, bytes):
            stderr = stderr.decode('utf-8', errors='replace')
            
        return {
            "stdout": stdout[:30000] if len(stdout) > 30000 else stdout,
            "stderr": stderr[:30000] if len(stderr) > 30000 else stderr,
            "returncode": -1,
            "cwd": cwd,
            "error": "Command timed out after 120 seconds"
        }
    
    except Exception as e:
        return {
            "stdout": "",
            "stderr": str(e),
            "returncode": -1,
            "cwd": cwd,
            "error": f"Command execution failed: {str(e)}"
        }

def directory_tree(
    ctx: RunContext,
    path: str,
    depth: int = 3,
    include_filtered: bool = False
) -> dict:
    """
    Generate a structured, indented view of files and directories with customizable depth and filtering.
    By default, excludes common development directories like .git and node_modules.
    
    Args:
        path: The path to the directory to view.
        depth: The maximum depth to traverse (0 for unlimited). Default is 3.
        include_filtered: Include directories that are normally filtered. Default is False.
    
    Returns:
        dict: Contains the directory tree as a formatted string under 'tree' key, or 'error' if failed.
    """
    if not is_path_safe(path):
        logger.warning(f"Path outside allowed directory blocked: {path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    # Common directories to filter by default
    FILTERED_DIRS = {
        '.git', 'node_modules', '__pycache__', '.venv', 'venv', 
        '.env', '.idea', '.vscode', 'dist', 'build', '.pytest_cache',
        '.mypy_cache', '.ruff_cache', '.coverage', 'htmlcov'
    }
    
    def build_tree(dir_path: str, prefix: str = "", current_depth: int = 0) -> list[str]:
        """Recursively build the directory tree."""
        if depth > 0 and current_depth >= depth:
            return []
        
        items = []
        try:
            entries = sorted(os.listdir(dir_path))
        except PermissionError:
            return [f"{prefix}[Permission Denied]"]
        except Exception as e:
            return [f"{prefix}[Error: {str(e)}]"]
        
        # Separate directories and files
        dirs = []
        files = []
        for entry in entries:
            entry_path = os.path.join(dir_path, entry)
            if os.path.isdir(entry_path):
                dirs.append(entry)
            else:
                files.append(entry)
        
        # Process directories first
        for i, dir_name in enumerate(dirs):
            is_last_dir = (i == len(dirs) - 1) and len(files) == 0
            entry_path = os.path.join(dir_path, dir_name)
            
            # Check if directory should be filtered
            if not include_filtered and dir_name in FILTERED_DIRS:
                items.append(f"{prefix}{'└── ' if is_last_dir else '├── '}{dir_name}/ [filtered]")
                continue
            
            # Add directory with trailing slash
            items.append(f"{prefix}{'└── ' if is_last_dir else '├── '}{dir_name}/")
            
            # Recursively add subdirectory contents
            new_prefix = prefix + ("    " if is_last_dir else "│   ")
            sub_items = build_tree(entry_path, new_prefix, current_depth + 1)
            items.extend(sub_items)
        
        # Process files
        for i, file_name in enumerate(files):
            is_last = i == len(files) - 1
            items.append(f"{prefix}{'└── ' if is_last else '├── '}{file_name}")
        
        return items
    
    try:
        # Get the base directory name
        base_name = os.path.basename(os.path.abspath(path))
        if not base_name:
            base_name = path
        
        # Build the tree
        tree_lines = [f"{base_name}/"]
        tree_lines.extend(build_tree(path, "", 0))
        
        return {"tree": "\n".join(tree_lines)}
    
    except Exception as e:
        return {"error": str(e)}

def read(
    ctx: RunContext,
    file_path: str,
    offset: int = 0,
    limit: int = 2000
) -> dict:
    """
    Access and retrieve content from files on the local filesystem using absolute paths.
    Specify line offsets and limits to handle large files efficiently.
    Supports reading up to 2000 lines, truncating excessively long lines, and returns results in a numbered format.
    
    Args:
        file_path: The absolute path to the file to read.
        offset: The line number to start reading from. Only provide if the file is too large to read at once. Default is 0.
        limit: The number of lines to read. Only provide if the file is too large to read at once. Default is 2000.
    
    Returns:
        dict: Contains the file content under the 'content' key (cat -n format), or 'error' if failed.
    """
    if not is_path_safe(file_path):
        logger.warning(f"Read attempt outside allowed directory blocked: {file_path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    if not os.path.isabs(file_path):
        return {"error": "file_path must be absolute"}
    
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            lines = []
            for i, line in enumerate(f):
                # Skip lines before offset
                if i < offset:
                    continue
                # Stop if we've read enough lines
                if len(lines) >= limit:
                    break
                # Truncate long lines
                if len(line) > 2000:
                    line = line[:2000] + '\n'
                # Format with line numbers (cat -n style)
                lines.append(f"{i+1}\t{line.rstrip()}\n")
            
            content = ''.join(lines)
        
        return {"content": content}
    
    except FileNotFoundError:
        return {"error": f"File not found: {file_path}"}
    except PermissionError:
        return {"error": f"Permission denied: {file_path}"}
    except UnicodeDecodeError:
        return {"error": f"Unable to decode file as UTF-8: {file_path}"}
    except Exception as e:
        return {"error": str(e)}

def edit(
    ctx: RunContext,
    file_path: str,
    old_string: str,
    new_string: str,
    expected_replacements: int = 1
) -> dict:
    """
    Performs exact string replacements in files with strict validation of occurrence count.
    Ensures precise file modifications by matching text exactly, including whitespace and indentation.
    
    Args:
        file_path: The absolute path to the file to modify (must be absolute, not relative).
        old_string: The text to replace (must match the file contents exactly, including all whitespace and indentation).
        new_string: The edited text to replace the old_string.
        expected_replacements: The expected number of replacements to perform. Defaults to 1 if not specified.
    
    Returns:
        dict: Contains 'success' (bool), 'replacements' (int), or 'error' (str) if failed.
    """
    if not is_path_safe(file_path):
        logger.warning(f"Edit attempt outside allowed directory blocked: {file_path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    if not os.path.isabs(file_path):
        return {"error": "file_path must be absolute"}
    
    if old_string == new_string:
        return {"error": "old_string and new_string must be different"}
    
    try:
        # Read the file content
        with open(file_path, "r") as f:
            content = f.read()
        
        # Count actual occurrences
        actual_count = content.count(old_string)
        
        # Validate occurrence count
        if actual_count == 0:
            return {
                "success": False,
                "replacements": 0,
                "error": f"No occurrences of old_string found in {file_path}"
            }
        
        if actual_count != expected_replacements:
            return {
                "success": False,
                "replacements": 0,
                "error": f"Expected {expected_replacements} replacement(s) but found {actual_count} occurrence(s) in {file_path}"
            }
        
        # Perform the replacement
        new_content = content.replace(old_string, new_string)
        
        # Write the modified content back
        with open(file_path, "w") as f:
            f.write(new_content)
        
        return {
            "success": True,
            "replacements": actual_count
        }
    
    except FileNotFoundError:
        return {"error": f"File not found: {file_path}"}
    except PermissionError:
        return {"error": f"Permission denied: {file_path}"}
    except Exception as e:
        return {"error": str(e)}

def multi_edit(
    ctx: RunContext,
    file_path: str,
    edits: list[dict]
) -> dict:
    """
    Perform multiple find-and-replace operations on a single file in one atomic sequence.
    Ideal for applying several changes efficiently while ensuring all edits succeed or none are applied.
    
    Args:
        file_path: The absolute path to the file to modify (must be absolute, not relative).
        edits: Array of edit operations to perform sequentially on the file.
               Each edit contains 'old_string', 'new_string', and optional 'expected_replacements'.
    
    Returns:
        dict: Contains 'success' (bool), 'results' (list of dicts with 'replacements'), or 'error' (str) if failed.
    """
    if not is_path_safe(file_path):
        logger.warning(f"Multi-edit attempt outside allowed directory blocked: {file_path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    if not os.path.isabs(file_path):
        return {"error": "file_path must be absolute"}
    
    if not edits:
        return {"error": "edits array cannot be empty"}
    
    # Read the original content
    try:
        if os.path.exists(file_path):
            with open(file_path, "r") as f:
                original_content = f.read()
        else:
            # File creation case - first edit must have empty old_string
            if edits[0].get('old_string', '') == '':
                original_content = ''
            else:
                return {"error": f"File {file_path} does not exist and first edit is not a creation"}
    except PermissionError:
        return {"error": f"Permission denied: {file_path}"}
    except Exception as e:
        return {"error": f"Failed to read file: {str(e)}"}
    
    # Apply edits sequentially
    content = original_content
    results = []
    
    for i, edit in enumerate(edits):
        old_string = edit.get('old_string', '')
        new_string = edit.get('new_string', '')
        expected_replacements = edit.get('expected_replacements', 1)
        
        # Validate edit
        if old_string == new_string:
            return {"error": f"Edit {i}: old_string and new_string must be different"}
        
        # Handle file creation (first edit with empty old_string)
        if old_string == '' and i == 0 and not os.path.exists(file_path):
            content = new_string
            results.append({"replacements": 1})
            continue
        
        if old_string == '':
            return {"error": f"Edit {i}: old_string cannot be empty except for file creation"}
        
        # Count occurrences
        actual_count = content.count(old_string)
        
        # Validate occurrence count
        if actual_count == 0:
            return {"error": f"Edit {i}: No occurrences of old_string found"}
        
        if actual_count != expected_replacements:
            return {"error": f"Edit {i}: Expected {expected_replacements} replacement(s) but found {actual_count} occurrence(s)"}
        
        # Perform replacement
        content = content.replace(old_string, new_string)
        results.append({"replacements": actual_count})
    
    # Write the modified content (atomic - only if all edits succeeded)
    try:
        with open(file_path, "w") as f:
            f.write(content)
        return {
            "success": True,
            "results": results
        }
    except PermissionError:
        return {"error": f"Permission denied writing to: {file_path}"}
    except Exception as e:
        return {"error": f"Failed to write file: {str(e)}"}

def grep(
    ctx: RunContext,
    pattern: str,
    path: str = ".",
    include: str = "*"
) -> dict:
    """
    Search file contents using regular expressions to find specific patterns across codebases.
    Filter results by file type and retrieve paths sorted by modification time.
    
    Args:
        pattern: The regular expression pattern to search for in file contents.
        path: The directory to search in. Defaults to the current working directory.
        include: File pattern to include in the search (e.g. "*.js", "*.{ts,tsx}"). Defaults to "*".
    
    Returns:
        dict: Contains 'files' (list of file paths with at least one match, sorted by modification time), or 'error' (str) if failed.
    """
    import subprocess
    
    # Resolve path (handle "." as current directory)
    search_dir = os.getcwd() if path == "." else path
    
    if not is_path_safe(search_dir):
        logger.warning(f"Search attempt outside allowed directory blocked: {search_dir}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    cmd = ["rg", "--files-with-matches", pattern]
    
    # Always apply the include pattern if not "*"
    if include != "*":
        cmd.extend(["--glob", include])
    
    try:
        proc = subprocess.run(cmd, cwd=search_dir, capture_output=True, text=True)
        if proc.returncode not in (0, 1):  # 0 = matches found, 1 = no matches
            return {"error": proc.stderr.strip() if proc.stderr else "Search failed"}
        
        files = proc.stdout.splitlines() if proc.stdout else []
        
        # Convert to absolute paths and sort by modification time
        absolute_files = []
        for f in files:
            abs_path = os.path.join(search_dir, f) if not os.path.isabs(f) else f
            if os.path.exists(abs_path):
                absolute_files.append(abs_path)
        
        # Sort by modification time (newest first)
        absolute_files.sort(key=lambda f: os.path.getmtime(f), reverse=True)
        
        return {"files": absolute_files}
    
    except FileNotFoundError:
        return {"error": "ripgrep (rg) is not installed or not in PATH"}
    except Exception as e:
        return {"error": str(e)}

def glob(
    ctx: RunContext,
    pattern: str,
    path: Optional[str] = None
) -> dict:
    """
    Find files by glob pattern, optionally searching in a specific directory.
    Returns matching file paths sorted by modification time (newest first).

    Args:
        pattern: Glob pattern to match files.
        path: Directory to search in. Optional.

    Returns:
        dict: Contains a list of file paths under the 'files' key, or 'error' if failed.
    """
    import os
    search_dir = path if path else os.getcwd()
    
    if not is_path_safe(search_dir):
        logger.warning(f"Find files attempt outside allowed directory blocked: {search_dir}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    try:
        full_pattern = os.path.join(search_dir, pattern)
        files = glob_module.glob(full_pattern, recursive=True)
        files = sorted(files, key=lambda f: os.path.getmtime(f), reverse=True)
        return {"files": files}
    except Exception as e:
        return {"error": str(e)}

def write(
    ctx: RunContext,
    file_path: str,
    content: str
) -> dict:
    """
    Write or overwrite files on the local filesystem with precise content.
    Ensure existing files are read first to avoid errors. Use only for required modifications, adhering to codebase integrity.
    
    This tool will overwrite the existing file if there is one at the provided path.
    If this is an existing file, you MUST use the Read tool first to read the file's contents.
    ALWAYS prefer editing existing files in the codebase. NEVER write new files unless explicitly required.
    
    Args:
        file_path: The absolute path to the file to write (must be absolute, not relative).
        content: The content to write to the file.
    
    Returns:
        dict: Contains 'success' (bool), or 'error' (str) if failed.
    """
    if not is_path_safe(file_path):
        logger.warning(f"Write attempt outside allowed directory blocked: {file_path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    if not os.path.isabs(file_path):
        return {"error": "file_path must be absolute"}
    
    if not content:
        return {"error": "content cannot be empty"}
    
    try:
        # Create directory if it doesn't exist
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)
        
        return {"success": True}
    
    except PermissionError:
        return {"error": f"Permission denied: {file_path}"}
    except Exception as e:
        return {"error": str(e)}

def think(
    ctx: RunContext,
    thought: str
) -> dict:
    """
    Log and organize detailed thought processes for code-related tasks like debugging, refactoring, or feature design.
    Use for brainstorming solutions, hypothesis testing, or planning implementation strategies.
    
    Args:
        thought: The detailed thought process to record.
    
    Returns:
        dict: Contains 'success' (bool) indicating the thought was recorded.
    """
    if not thought or not thought.strip():
        return {"error": "Thought cannot be empty"}
    
    # Log the thought process
    logger.info(f"[THINK] {thought}")
    
    return {
        "success": True,
        "message": "Thought process recorded successfully"
    }

def todo_read(
    ctx: RunContext,
    session_id: str | int | float
) -> dict:
    """
    Track and manage your to-do list during a session by reading task status, priority, and content.
    Use this tool frequently to prioritize work, clarify next steps, and stay aligned with ongoing tasks.
    
    Args:
        session_id: Unique identifier for the Claude Desktop session (generate using timestamp command).
    
    Returns:
        dict: Contains 'todos' (list of todo items) with status, priority, and content, or 'error' if failed.
    """
    import json
    from pathlib import Path
    
    # Convert session_id to string for consistency
    session_id = str(session_id)
    
    # Define the todos directory and file path
    todos_dir = Path.home() / ".rethink" / "todos"
    todos_file = todos_dir / f"session_{session_id}.json"
    
    try:
        # Check if todos file exists
        if not todos_file.exists():
            # Return empty list if no todos exist yet
            return {
                "todos": [],
                "session_id": session_id,
                "message": "No todos exist for this session yet"
            }
        
        # Read the todos file
        with open(todos_file, "r", encoding="utf-8") as f:
            todos_data = json.load(f)
        
        # Validate data structure
        if not isinstance(todos_data, dict):
            return {"error": "Invalid todo file format"}
        
        todos = todos_data.get("todos", [])
        
        # Format todos for output
        formatted_todos = []
        for i, todo in enumerate(todos):
            formatted_todo = {
                "index": i,
                "content": todo.get("content", ""),
                "status": todo.get("status", "pending"),
                "priority": todo.get("priority", "normal"),
                "created_at": todo.get("created_at", ""),
                "updated_at": todo.get("updated_at", "")
            }
            
            # Add optional fields if they exist
            if "completed_at" in todo:
                formatted_todo["completed_at"] = todo["completed_at"]
            if "notes" in todo:
                formatted_todo["notes"] = todo["notes"]
            
            formatted_todos.append(formatted_todo)
        
        # Calculate summary statistics
        total = len(todos)
        completed = sum(1 for t in todos if t.get("status") == "completed")
        in_progress = sum(1 for t in todos if t.get("status") == "in_progress")
        pending = sum(1 for t in todos if t.get("status") == "pending")
        
        return {
            "todos": formatted_todos,
            "session_id": session_id,
            "summary": {
                "total": total,
                "completed": completed,
                "in_progress": in_progress,
                "pending": pending
            }
        }
    
    except json.JSONDecodeError:
        return {"error": f"Failed to parse todo file for session {session_id}"}
    except PermissionError:
        return {"error": f"Permission denied accessing todo file for session {session_id}"}
    except Exception as e:
        return {"error": f"Failed to read todos: {str(e)}"}

def notebook_read(
    ctx: RunContext,
    notebook_path: str
) -> dict:
    """
    Extract and display all cells, including code, text, and outputs, from a Jupyter notebook file 
    using its absolute path for comprehensive analysis and review.
    
    Args:
        notebook_path: The absolute path to the Jupyter notebook file to read (must be absolute, not relative).
    
    Returns:
        dict: Contains 'cells' (list of notebook cells with their content and outputs) or 'error' if failed.
    """
    import json
    
    if not is_path_safe(notebook_path):
        logger.warning(f"Notebook read attempt outside allowed directory blocked: {notebook_path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    if not os.path.isabs(notebook_path):
        return {"error": "notebook_path must be absolute"}
    
    if not notebook_path.endswith('.ipynb'):
        return {"error": "File must be a Jupyter notebook (.ipynb)"}
    
    try:
        with open(notebook_path, 'r', encoding='utf-8') as f:
            notebook_data = json.load(f)
        
        # Validate notebook structure
        if not isinstance(notebook_data, dict):
            return {"error": "Invalid notebook format: not a JSON object"}
        
        if 'cells' not in notebook_data:
            return {"error": "Invalid notebook format: missing 'cells' field"}
        
        # Extract metadata
        metadata = {
            "kernel": notebook_data.get("metadata", {}).get("kernelspec", {}).get("display_name", "Unknown"),
            "language": notebook_data.get("metadata", {}).get("language_info", {}).get("name", "Unknown"),
            "nbformat": notebook_data.get("nbformat", "Unknown"),
            "nbformat_minor": notebook_data.get("nbformat_minor", "Unknown")
        }
        
        # Process cells
        cells = []
        for i, cell in enumerate(notebook_data['cells']):
            cell_info = {
                "index": i,
                "cell_type": cell.get("cell_type", "unknown"),
                "execution_count": cell.get("execution_count"),
                "metadata": cell.get("metadata", {})
            }
            
            # Get cell source
            source = cell.get("source", [])
            if isinstance(source, list):
                cell_info["source"] = "".join(source)
            else:
                cell_info["source"] = source
            
            # Process outputs for code cells
            if cell.get("cell_type") == "code" and "outputs" in cell:
                outputs = []
                for output in cell["outputs"]:
                    output_info = {
                        "output_type": output.get("output_type", "unknown")
                    }
                    
                    # Handle different output types
                    if output.get("output_type") == "stream":
                        # Stream output (stdout, stderr)
                        text = output.get("text", [])
                        if isinstance(text, list):
                            output_info["text"] = "".join(text)
                        else:
                            output_info["text"] = text
                        output_info["stream"] = output.get("name", "stdout")
                    
                    elif output.get("output_type") == "execute_result":
                        # Execution result
                        output_info["execution_count"] = output.get("execution_count")
                        output_info["data"] = output.get("data", {})
                        # Extract plain text if available
                        if "text/plain" in output_info["data"]:
                            plain_text = output_info["data"]["text/plain"]
                            if isinstance(plain_text, list):
                                output_info["text"] = "".join(plain_text)
                            else:
                                output_info["text"] = plain_text
                    
                    elif output.get("output_type") == "display_data":
                        # Display data (plots, images, etc.)
                        output_info["data"] = output.get("data", {})
                        # Extract plain text representation if available
                        if "text/plain" in output_info["data"]:
                            plain_text = output_info["data"]["text/plain"]
                            if isinstance(plain_text, list):
                                output_info["text"] = "".join(plain_text)
                            else:
                                output_info["text"] = plain_text
                    
                    elif output.get("output_type") == "error":
                        # Error output
                        output_info["ename"] = output.get("ename", "Unknown")
                        output_info["evalue"] = output.get("evalue", "")
                        traceback = output.get("traceback", [])
                        if isinstance(traceback, list):
                            output_info["traceback"] = "\n".join(traceback)
                        else:
                            output_info["traceback"] = traceback
                    
                    outputs.append(output_info)
                
                cell_info["outputs"] = outputs
            
            # Process attachments for markdown cells
            if cell.get("cell_type") == "markdown" and "attachments" in cell:
                cell_info["attachments"] = list(cell["attachments"].keys())
            
            cells.append(cell_info)
        
        return {
            "notebook_path": notebook_path,
            "metadata": metadata,
            "cells": cells,
            "total_cells": len(cells),
            "cell_types": {
                "code": sum(1 for c in cells if c["cell_type"] == "code"),
                "markdown": sum(1 for c in cells if c["cell_type"] == "markdown"),
                "raw": sum(1 for c in cells if c["cell_type"] == "raw"),
                "other": sum(1 for c in cells if c["cell_type"] not in ["code", "markdown", "raw"])
            }
        }
    
    except FileNotFoundError:
        return {"error": f"Notebook file not found: {notebook_path}"}
    except json.JSONDecodeError as e:
        return {"error": f"Invalid JSON in notebook file: {str(e)}"}
    except PermissionError:
        return {"error": f"Permission denied: {notebook_path}"}
    except Exception as e:
        return {"error": f"Failed to read notebook: {str(e)}"}

def notebook_edit(
    ctx: RunContext,
    notebook_path: str,
    cell_number: int,
    edit_mode: str = "replace",
    cell_type: str = "code",
    new_source: str = ""
) -> dict:
    """
    Edit, insert, or delete cells in Jupyter notebooks (.ipynb files) by specifying the cell index and new content.
    Supports code or markdown cell types for precise modifications.
    
    Args:
        notebook_path: The absolute path to the Jupyter notebook file to edit (must be absolute, not relative).
        cell_number: The index of the cell to edit (0-based).
        edit_mode: The type of edit to make (replace, insert, delete). Defaults to replace.
        cell_type: The type of the cell (code or markdown). Defaults to code. Required for insert mode.
        new_source: The new source for the cell. Required for replace and insert modes.
    
    Returns:
        dict: Contains 'success' (bool) and operation details, or 'error' if failed.
    """
    import json
    import copy
    
    if not is_path_safe(notebook_path):
        logger.warning(f"Notebook edit attempt outside allowed directory blocked: {notebook_path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    if not os.path.isabs(notebook_path):
        return {"error": "notebook_path must be absolute"}
    
    if not notebook_path.endswith('.ipynb'):
        return {"error": "File must be a Jupyter notebook (.ipynb)"}
    
    if cell_number < 0:
        return {"error": "cell_number must be non-negative"}
    
    # Validate edit_mode
    valid_edit_modes = {"replace", "insert", "delete"}
    if edit_mode not in valid_edit_modes:
        return {"error": f"Invalid edit_mode: {edit_mode}. Must be one of: {valid_edit_modes}"}
    
    # Validate cell_type
    valid_cell_types = {"code", "markdown"}
    if cell_type not in valid_cell_types:
        return {"error": f"Invalid cell_type: {cell_type}. Must be one of: {valid_cell_types}"}
    
    # For replace and insert modes, new_source is required (can be empty string though)
    if edit_mode in ["replace", "insert"] and new_source is None:
        return {"error": f"new_source is required for {edit_mode} mode"}
    
    try:
        # Read the notebook
        with open(notebook_path, 'r', encoding='utf-8') as f:
            notebook_data = json.load(f)
        
        # Validate notebook structure
        if not isinstance(notebook_data, dict):
            return {"error": "Invalid notebook format: not a JSON object"}
        
        if 'cells' not in notebook_data:
            return {"error": "Invalid notebook format: missing 'cells' field"}
        
        cells = notebook_data['cells']
        original_cell_count = len(cells)
        
        # Validate cell_number for the operation
        if edit_mode == "replace" and cell_number >= original_cell_count:
            return {"error": f"Cell number {cell_number} out of range. Notebook has {original_cell_count} cells"}
        
        if edit_mode == "delete" and cell_number >= original_cell_count:
            return {"error": f"Cell number {cell_number} out of range. Notebook has {original_cell_count} cells"}
        
        if edit_mode == "insert" and cell_number > original_cell_count:
            return {"error": f"Cell number {cell_number} out of range for insertion. Can insert at positions 0 to {original_cell_count}"}
        
        # Initialize variables that may be unbound in some paths
        formatted_source: list[str] = []
        operation_detail: str = ""
        
        # Prepare the source (handle string vs list format)
        if edit_mode != "delete":
            # Split source into lines for notebook format
            if new_source:
                source_lines = new_source.split('\n')
                # Add newline characters except for the last line
                formatted_source = []
                for i, line in enumerate(source_lines):
                    if i < len(source_lines) - 1:
                        formatted_source.append(line + '\n')
                    else:
                        # Last line only gets newline if original ended with one
                        if new_source.endswith('\n'):
                            formatted_source.append(line + '\n')
                        else:
                            formatted_source.append(line) if line else []
            else:
                formatted_source = []
        
        # Perform the operation
        if edit_mode == "replace":
            # Store original cell info
            original_cell = copy.deepcopy(cells[cell_number])
            original_type = original_cell.get("cell_type", "code")
            
            # Replace the cell content
            cells[cell_number]["source"] = formatted_source
            
            # Update cell type if different
            if cell_type != original_type:
                cells[cell_number]["cell_type"] = cell_type
                
                # Handle type-specific fields
                if cell_type == "code":
                    # Add code-specific fields if missing
                    if "outputs" not in cells[cell_number]:
                        cells[cell_number]["outputs"] = []
                    if "execution_count" not in cells[cell_number]:
                        cells[cell_number]["execution_count"] = None
                    # Remove markdown-specific fields
                    cells[cell_number].pop("attachments", None)
                elif cell_type == "markdown":
                    # Remove code-specific fields
                    cells[cell_number].pop("outputs", None)
                    cells[cell_number].pop("execution_count", None)
            
            # Clear outputs for code cells when content changes
            if cell_type == "code":
                cells[cell_number]["outputs"] = []
                cells[cell_number]["execution_count"] = None
            
            operation_detail = f"Replaced cell {cell_number} ({original_type} -> {cell_type})"
        
        elif edit_mode == "insert":
            # Create new cell
            new_cell = {
                "cell_type": cell_type,
                "metadata": {},
                "source": formatted_source
            }
            
            # Add type-specific fields
            if cell_type == "code":
                new_cell["outputs"] = []
                new_cell["execution_count"] = None
            
            # Insert at specified position
            cells.insert(cell_number, new_cell)
            operation_detail = f"Inserted new {cell_type} cell at position {cell_number}"
        
        elif edit_mode == "delete":
            # Store info about deleted cell
            deleted_cell = cells[cell_number]
            deleted_type = deleted_cell.get("cell_type", "unknown")
            
            # Delete the cell
            cells.pop(cell_number)
            operation_detail = f"Deleted {deleted_type} cell at position {cell_number}"
        
        else:
            # This should not happen due to validation above, but needed for type safety
            return {"error": f"Invalid edit_mode: {edit_mode}. Must be one of: replace, insert, delete"}
        
        # Update notebook data
        notebook_data['cells'] = cells
        
        # Write back to file
        with open(notebook_path, 'w', encoding='utf-8') as f:
            json.dump(notebook_data, f, indent=1)
        
        return {
            "success": True,
            "operation": edit_mode,
            "detail": operation_detail,
            "notebook_path": notebook_path,
            "original_cell_count": original_cell_count,
            "new_cell_count": len(cells),
            "cell_number": cell_number,
            "cell_type": cell_type if edit_mode != "delete" else None
        }
    
    except FileNotFoundError:
        return {"error": f"Notebook file not found: {notebook_path}"}
    except json.JSONDecodeError as e:
        return {"error": f"Invalid JSON in notebook file: {str(e)}"}
    except PermissionError:
        return {"error": f"Permission denied: {notebook_path}"}
    except Exception as e:
        return {"error": f"Failed to edit notebook: {str(e)}"}

def todo_write(
    ctx: RunContext,
    session_id: str | int | float,
    todos: list[dict]
) -> dict:
    """
    Create and manage structured task lists for coding sessions to organize multi-step tasks, 
    track progress, and ensure thoroughness in completing complex projects.
    
    Args:
        session_id: Unique identifier for the Claude Desktop session (generate using timestamp command).
        todos: The complete todo list to store for this session. Each todo must have content, status, priority, and id.
    
    Returns:
        dict: Contains 'success' (bool) and 'message' or 'error' if failed.
    """
    import json
    from pathlib import Path
    from datetime import datetime
    
    # Convert session_id to string for consistency
    session_id = str(session_id)
    
    # Validate todos list
    if not todos:
        return {"error": "todos list cannot be empty"}
    
    # Validate each todo item
    required_fields = {"content", "status", "priority", "id"}
    valid_statuses = {"pending", "in_progress", "completed", "cancelled"}
    valid_priorities = {"high", "medium", "low"}
    
    for i, todo in enumerate(todos):
        # Check required fields
        missing_fields = required_fields - set(todo.keys())
        if missing_fields:
            return {"error": f"Todo item {i} missing required fields: {missing_fields}"}
        
        # Validate status
        if todo["status"] not in valid_statuses:
            return {"error": f"Todo item {i} has invalid status: {todo['status']}. Must be one of: {valid_statuses}"}
        
        # Validate priority
        if todo["priority"] not in valid_priorities:
            return {"error": f"Todo item {i} has invalid priority: {todo['priority']}. Must be one of: {valid_priorities}"}
        
        # Validate content is not empty
        if not todo["content"] or not todo["content"].strip():
            return {"error": f"Todo item {i} has empty content"}
        
        # Validate id is not empty
        if not todo["id"] or len(todo["id"]) < 3:
            return {"error": f"Todo item {i} has invalid id (must be at least 3 characters)"}
    
    # Check for duplicate IDs
    ids = [todo["id"] for todo in todos]
    if len(ids) != len(set(ids)):
        return {"error": "Duplicate todo IDs found"}
    
    # Count in_progress items
    in_progress_count = sum(1 for todo in todos if todo["status"] == "in_progress")
    if in_progress_count > 1:
        return {"error": f"Only one task can be in_progress at a time. Found {in_progress_count} in_progress tasks"}
    
    # Define the todos directory and file path
    todos_dir = Path.home() / ".rethink" / "todos"
    todos_file = todos_dir / f"session_{session_id}.json"
    
    try:
        # Create directory if it doesn't exist
        todos_dir.mkdir(parents=True, exist_ok=True)
        
        # Add timestamps to todos
        current_time = datetime.now().isoformat()
        
        # Check if file exists to preserve created_at timestamps
        existing_todos = {}
        if todos_file.exists():
            try:
                with open(todos_file, "r", encoding="utf-8") as f:
                    existing_data = json.load(f)
                    for todo in existing_data.get("todos", []):
                        existing_todos[todo.get("id")] = todo
            except:
                pass  # If we can't read existing file, start fresh
        
        # Process todos with timestamps
        processed_todos = []
        for todo in todos:
            processed_todo = {
                "id": todo["id"],
                "content": todo["content"],
                "status": todo["status"],
                "priority": todo["priority"],
                "updated_at": current_time
            }
            
            # Preserve created_at if todo existed before
            if todo["id"] in existing_todos:
                processed_todo["created_at"] = existing_todos[todo["id"]].get("created_at", current_time)
            else:
                processed_todo["created_at"] = current_time
            
            # Add completed_at timestamp if status is completed
            if todo["status"] == "completed":
                if todo["id"] in existing_todos and existing_todos[todo["id"]].get("status") == "completed":
                    # Preserve existing completed_at
                    processed_todo["completed_at"] = existing_todos[todo["id"]].get("completed_at", current_time)
                else:
                    # New completion
                    processed_todo["completed_at"] = current_time
            
            # Add optional notes field if provided
            if "notes" in todo and todo["notes"]:
                processed_todo["notes"] = todo["notes"]
            
            processed_todos.append(processed_todo)
        
        # Prepare data to save
        todos_data = {
            "session_id": session_id,
            "updated_at": current_time,
            "todos": processed_todos
        }
        
        # Write to file
        with open(todos_file, "w", encoding="utf-8") as f:
            json.dump(todos_data, f, indent=2)
        
        # Calculate summary
        total = len(processed_todos)
        completed = sum(1 for t in processed_todos if t["status"] == "completed")
        in_progress = sum(1 for t in processed_todos if t["status"] == "in_progress")
        pending = sum(1 for t in processed_todos if t["status"] == "pending")
        cancelled = sum(1 for t in processed_todos if t["status"] == "cancelled")
        
        return {
            "success": True,
            "message": f"Todo list updated successfully",
            "session_id": session_id,
            "summary": {
                "total": total,
                "completed": completed,
                "in_progress": in_progress,
                "pending": pending,
                "cancelled": cancelled
            }
        }
    
    except PermissionError:
        return {"error": f"Permission denied writing todo file for session {session_id}"}
    except Exception as e:
        return {"error": f"Failed to write todos: {str(e)}"}

def batch(
    ctx: RunContext,
    description: str,
    invocations: list[dict[str, Any]]
) -> dict:
    """
    Execute multiple tool operations in one request to streamline workflows, reduce latency, and minimize context usage.
    Runs tools in parallel when possible, otherwise serially.
    
    Args:
        description: A short (3-5 word) description of the batch operation.
        invocations: List of tool invocations with 'tool_name' and 'input' fields.
    
    Returns:
        dict: Contains 'success' (bool) and 'results' (list of tool outputs), or 'error' if failed.
    """
    if not invocations:
        return {"error": "invocations list cannot be empty"}
    
    # Tools that can be run in parallel (read-only operations)
    PARALLEL_TOOLS = {"read", "directory_tree", "grep", "glob", "run_command", "notebook_read"}
    
    # Tools that must be run serially (write operations - not available in batch)
    SERIAL_TOOLS = {"write", "edit", "multi_edit", "notebook_edit"}
    
    results = []
    parallel_batch = []
    
    try:
        for invocation in invocations:
            tool_name = invocation.get("tool_name", "")
            input_params = invocation.get("input", {})
            
            if not tool_name:
                results.append({"error": "tool_name is required for each invocation"})
                continue
            
            # Check if tool is available for batching
            if tool_name in SERIAL_TOOLS:
                results.append({"error": f"Tool '{tool_name}' is not available for batch execution"})
                continue
            
            # Get the actual function by name (no mapping needed since names match)
            tool_func = globals().get(tool_name)
            if not tool_func:
                results.append({"error": f"Unknown or unsupported tool: {tool_name}"})
                continue
            
            # Collect tools for parallel execution
            if tool_name in PARALLEL_TOOLS:
                parallel_batch.append((tool_func, input_params, len(results)))
                results.append(None)  # Placeholder
            else:
                # Execute other tools immediately (though all should be in PARALLEL_TOOLS)
                try:
                    result = tool_func(ctx, **input_params)
                    results.append(result)
                except Exception as e:
                    results.append({"error": f"Error executing {tool_name}: {str(e)}"})
        
        # Execute parallel batch
        if parallel_batch:
            with ThreadPoolExecutor(max_workers=min(len(parallel_batch), 10)) as executor:
                future_to_index = {}
                for tool_func, input_params, index in parallel_batch:
                    future = executor.submit(tool_func, ctx, **input_params)
                    future_to_index[future] = index
                
                for future in as_completed(future_to_index):
                    index = future_to_index[future]
                    try:
                        result = future.result(timeout=30)
                        results[index] = result
                    except Exception as e:
                        results[index] = {"error": f"Error in parallel execution: {str(e)}"}
        
        return {
            "success": True,
            "description": description,
            "results": results
        }
    
    except Exception as e:
        return {"error": f"Batch execution failed: {str(e)}"}

def content_replace(
    ctx: RunContext,
    pattern: str,
    replacement: str,
    path: str,
    file_pattern: str = "*",
    dry_run: bool = False
) -> dict:
    """
    Search and replace text patterns in multiple files within specified directories.
    Preview changes with dry-run mode before applying them directly to files.
    
    Args:
        pattern: Text pattern to search for in files.
        replacement: Text to replace the pattern with (can be empty string).
        path: Path to file or directory to search in.
        file_pattern: File name pattern to match (default: all files).
        dry_run: If True, only preview changes without modifying files.
    
    Returns:
        dict: Contains 'changes' (list of file changes), 'total_replacements' (count), or 'error' if failed.
    """
    if not is_path_safe(path):
        logger.warning(f"Content replace attempt outside allowed directory blocked: {path}")
        return {"error": f"Path is outside the allowed directory: {ALLOWED_DIR}"}
    
    import fnmatch
    
    changes = []
    total_replacements = 0
    
    try:
        # Check if path is a file or directory
        if os.path.isfile(path):
            # Single file operation
            files_to_process = [path]
        elif os.path.isdir(path):
            # Directory operation - find all matching files
            files_to_process = []
            for root, dirs, files in os.walk(path):
                # Filter out common directories to avoid
                dirs[:] = [d for d in dirs if d not in {'.git', 'node_modules', '__pycache__', '.venv', 'venv'}]
                
                for file in files:
                    if fnmatch.fnmatch(file, file_pattern):
                        file_path = os.path.join(root, file)
                        files_to_process.append(file_path)
        else:
            return {"error": f"Path does not exist: {path}"}
        
        # Process each file
        for file_path in files_to_process:
            try:
                # Skip binary files
                with open(file_path, 'rb') as f:
                    # Read first 8192 bytes to check if binary
                    chunk = f.read(8192)
                    if b'\0' in chunk:
                        continue  # Skip binary files
                
                # Read text file
                with open(file_path, 'r', encoding='utf-8') as f:
                    original_content = f.read()
                
                # Count occurrences
                count = original_content.count(pattern)
                if count == 0:
                    continue
                
                # Create new content with replacements
                new_content = original_content.replace(pattern, replacement)
                
                # Calculate line numbers where changes occur
                lines_with_changes = []
                for line_num, line in enumerate(original_content.splitlines(), 1):
                    if pattern in line:
                        lines_with_changes.append(line_num)
                
                change_info = {
                    "file": file_path,
                    "replacements": count,
                    "lines": lines_with_changes[:10] if len(lines_with_changes) > 10 else lines_with_changes  # Limit line numbers shown
                }
                
                if dry_run:
                    # In dry-run mode, show preview of changes
                    preview_lines = []
                    for line_num in lines_with_changes[:3]:  # Show first 3 changes as preview
                        old_line = original_content.splitlines()[line_num - 1]
                        new_line = old_line.replace(pattern, replacement)
                        preview_lines.append({
                            "line": line_num,
                            "old": old_line.strip()[:100],  # Truncate long lines
                            "new": new_line.strip()[:100]
                        })
                    change_info["preview"] = preview_lines
                else:
                    # Apply changes
                    with open(file_path, 'w', encoding='utf-8') as f:
                        f.write(new_content)
                    change_info["status"] = "modified"
                
                changes.append(change_info)
                total_replacements += count
                
            except UnicodeDecodeError:
                # Skip files that can't be decoded as UTF-8
                continue
            except PermissionError:
                changes.append({
                    "file": file_path,
                    "error": "Permission denied"
                })
            except Exception as e:
                changes.append({
                    "file": file_path,
                    "error": str(e)
                })
        
        return {
            "dry_run": dry_run,
            "changes": changes,
            "total_replacements": total_replacements,
            "files_modified": len(changes) if not dry_run else 0,
            "files_found": len(changes)
        }
    
    except Exception as e:
        return {"error": f"Content replace failed: {str(e)}"}