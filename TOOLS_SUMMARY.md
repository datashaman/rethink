# Rethink Tools Summary

## Complete List of Implemented Tools

### File Operations
1. **read** - Read file contents with line numbers (cat -n format)
   - Parameters: file_path, offset (default: 0), limit (default: 2000)
   - Returns: File content or error

2. **write_file** - Write content to a file
   - Parameters: file_path, content
   - Returns: Success status or error

3. **edit** - Edit files with strict occurrence validation
   - Parameters: file_path, old_string, new_string, expected_replacements (default: 1)
   - Returns: Success status with replacement count

4. **multi_edit** - Multiple sequential edits in one atomic operation
   - Parameters: file_path, edits (array of edit operations)
   - Returns: Success status with results for each edit

5. **content_replace** - Search and replace across multiple files
   - Parameters: pattern, replacement, path, file_pattern (default: "*"), dry_run (default: false)
   - Returns: Changes list, total replacements, files modified

### Directory Operations
6. **directory_tree** - Generate tree view of directories
   - Parameters: path, depth (default: 3), include_filtered (default: false)
   - Returns: Formatted tree structure

7. **glob** - Find files by glob pattern
   - Parameters: pattern, path (optional)
   - Returns: List of matching files sorted by modification time

### Search Operations
8. **grep** - Search file contents using regex
   - Parameters: pattern, path (default: "."), include (default: "*")
   - Returns: List of files containing matches

### Command Execution
9. **run_command** - Execute shell commands securely
   - Parameters: command, cwd, shell_type (optional), use_login_shell (default: true)
   - Returns: stdout, stderr, returncode, cwd

### Jupyter Notebook Support
10. **notebook_read** - Read Jupyter notebook cells and outputs
    - Parameters: notebook_path
    - Returns: Cells with content, outputs, metadata

11. **notebook_edit** - Edit/insert/delete notebook cells
    - Parameters: notebook_path, cell_number, edit_mode (default: "replace"), cell_type (default: "code"), new_source
    - Returns: Success status with operation details

### Task Management
12. **todo_read** - Read todo list for session
    - Parameters: session_id
    - Returns: Todos list with status, priority, content

13. **todo_write** - Write/update todo list
    - Parameters: session_id, todos (array)
    - Returns: Success status with summary

14. **think** - Log thought processes
    - Parameters: thought
    - Returns: Success status

### Batch Operations
15. **batch** - Execute multiple tools in parallel/serial
    - Parameters: description, invocations (array)
    - Returns: Results from all invocations

## Dependencies Required

### Current Dependencies (in pyproject.toml)
- pydantic-ai>=0.0.20
- python-dotenv>=1.1.1
- jinja2>=3.1.0
- loguru>=0.7.3

### System Dependencies
- **ripgrep (rg)** - Required for grep tool functionality
- **git** - Used for git operations in main.py
- **bash/sh** - Required for run_command

### Python Standard Library Usage
- subprocess - Command execution
- json - JSON parsing for notebooks and todos
- pathlib - Path operations
- datetime - Timestamps for todos
- concurrent.futures - Parallel execution in batch
- glob - File pattern matching
- fnmatch - File pattern filtering
- copy - Deep copying for notebook editing
- shlex - Command parsing (imported but unused)
- os - File system operations

## Tool Mapping in Batch Function

The batch tool maps Claude Code tool names to internal function names:

```python
TOOL_MAP = {
    "read": "read",
    "directory_tree": "directory_tree", 
    "grep": "grep",
    "run_command": "run_command",
    "glob": "glob",
    "notebook_read": "notebook_read",
}
```

Parallel execution allowed for:
- read, directory_tree, grep, glob, run_command, notebook_read

Serial execution only (not available in batch):
- write, edit, multi_edit, notebook_edit

## Main.py Tool Registration

All tools are properly registered with the pydantic-ai Agent:
```python
tools=[
    run_command, directory_tree, read, edit, multi_edit, grep, glob, write_file,
    think, todo_read, todo_write, notebook_read, notebook_edit, batch, content_replace
]
```

## Notes

1. All file operations validate paths are within ALLOWED_DIR (current working directory)
2. All file paths must be absolute
3. Session tracking for todos uses ~/.rethink/todos/session_{id}.json
4. Notebook editing preserves cell metadata and handles type conversions
5. Command execution includes safety checks for dangerous patterns
6. Batch operations run read-only tools in parallel for efficiency