import subprocess
import glob
import shlex
from typing import Optional
from pydantic_ai import RunContext

def bash(
    ctx: RunContext,
    command: str,
    timeout: Optional[int] = None,
    description: Optional[str] = None
) -> dict:
    """
    Run a bash command on the local system.

    Args:
        command: The bash command to execute.
        timeout: Timeout in milliseconds (max 600000). Optional.
        description: Description of what this command does. Optional.

    Returns:
        dict: Contains 'stdout', 'stderr', 'returncode', and optionally 'description'.
    """
    try:
        timeout_sec = timeout / 1000 if timeout else None
        proc = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout_sec)
        result = {"stdout": proc.stdout, "stderr": proc.stderr, "returncode": proc.returncode}
    except subprocess.TimeoutExpired as e:
        result = {"stdout": e.stdout or '', "stderr": e.stderr or 'Process timed out', "returncode": -1}
    if description:
        result["description"] = description
    return result

def list_files(
    ctx: RunContext,
    path: str,
    ignore: Optional[list[str]] = None
) -> dict:
    """
    List files and directories in the given directory (non-recursive), optionally ignoring patterns.

    Args:
        path: Absolute path to the directory to list.
        ignore: List of glob patterns to ignore. Optional.

    Returns:
        dict: Contains a list of file and directory paths under the 'files' key.
    """
    import os
    import fnmatch
    result = []
    try:
        entries = os.listdir(path)
        for entry in entries:
            entry_path = os.path.join(path, entry)
            if ignore and any(fnmatch.fnmatch(entry_path, pattern) or fnmatch.fnmatch(entry, pattern) for pattern in ignore):
                continue
            result.append(entry_path)
    except Exception as e:
        return {"error": str(e)}
    return {"files": result}

def read_file(
    ctx: RunContext,
    file_path: str,
    offset: int = 0,
    limit: int = 2000
) -> dict:
    """
    Read a file from the local filesystem, returning up to 2000 lines by default, with optional offset and limit.
    Each line longer than 2000 characters is truncated. Output is formatted like `cat -n` (line numbers start at 1).

    Args:
        file_path: Absolute path to the file to read.
        offset: The line number to start reading from (0-based). Optional.
        limit: The number of lines to read. Optional.

    Returns:
        dict: Contains the file content under the 'content' key (cat -n format), or 'error' if failed.
    """
    try:
        with open(file_path, "r") as f:
            lines = []
            for i, line in enumerate(f):
                if i < offset:
                    continue
                if len(lines) >= limit:
                    break
                if len(line) > 2000:
                    line = line[:2000] + '\n'
                lines.append(f"{i+1}\t{line.rstrip()}\n")
            content = ''.join(lines)
        return {"content": content}
    except Exception as e:
        return {"error": str(e)}

def edit_file(
    ctx: RunContext,
    file_path: str,
    old_string: str,
    new_string: str,
    replace_all: bool = False
) -> dict:
    """
    Replace occurrences of old_string with new_string in the specified file.

    NOTE: The caller must ensure that read_file has been called for this file in the current session before calling edit_file. This function does not enforce that rule itself.

    Args:
        file_path: Absolute path to the file to modify.
        old_string: The text to replace.
        new_string: The replacement text (must be different from old_string).
        replace_all: If True, replace all occurrences. If False, replace only the first. Optional.

    Returns:
        dict: Contains 'success' (bool), 'replacements' (int), or 'error' (str) if failed.
    """
    if old_string == new_string:
        return {"error": "old_string and new_string must be different"}
    try:
        with open(file_path, "r") as f:
            content = f.read()
        if replace_all:
            count = content.count(old_string)
            new_content = content.replace(old_string, new_string)
        else:
            idx = content.find(old_string)
            if idx != -1:
                new_content = content[:idx] + new_string + content[idx+len(old_string):]
                count = 1
            else:
                new_content = content
                count = 0
        if count == 0:
            return {"success": False, "replacements": 0, "message": "No occurrences found."}
        with open(file_path, "w") as f:
            f.write(new_content)
        return {"success": True, "replacements": count}
    except Exception as e:
        return {"error": str(e)}

def multi_edit(
    ctx: RunContext,
    file_path: str,
    edits: list[dict]
) -> dict:
    """
    Perform multiple sequential, atomic string replacements on a file.

    Args:
        file_path: Absolute path to the file to modify.
        edits: List of edit dicts with 'old_string', 'new_string', and optional 'replace_all'.

    Returns:
        dict: Contains 'success' (bool), 'results' (list of dicts with 'replacements'), or 'error' (str) if failed.
    """
    import os
    if not os.path.isabs(file_path):
        return {"error": "file_path must be absolute"}
    if not edits:
        return {"success": True, "results": []}
    try:
        if os.path.exists(file_path):
            with open(file_path, "r") as f:
                original_content = f.read()
        else:
            if edits[0].get('old_string', '') == '':
                original_content = ''
            else:
                return {"error": f"File {file_path} does not exist and first edit is not a creation."}
    except Exception as e:
        return {"error": str(e)}
    content = original_content
    results = []
    for i, edit in enumerate(edits):
        old_string = edit.get('old_string', '')
        new_string = edit.get('new_string', '')
        replace_all = edit.get('replace_all', False)
        if old_string == new_string:
            return {"error": f"Edit {i}: old_string and new_string must be different."}
        if old_string == '' and i == 0 and not os.path.exists(file_path):
            content = new_string
            results.append({"replacements": 1})
            continue
        if old_string == '':
            return {"error": f"Edit {i}: old_string cannot be empty except for file creation."}
        if replace_all:
            count = content.count(old_string)
            if count == 0:
                return {"error": f"Edit {i}: old_string not found in file."}
            content = content.replace(old_string, new_string)
        else:
            idx = content.find(old_string)
            if idx == -1:
                return {"error": f"Edit {i}: old_string not found in file."}
            content = content[:idx] + new_string + content[idx+len(old_string):]
            count = 1
        results.append({"replacements": count})
    try:
        with open(file_path, "w") as f:
            f.write(content)
        return {"success": True, "results": results}
    except Exception as e:
        return {"error": str(e)}

def search_files(
    ctx: RunContext,
    pattern: str,
    path: Optional[str] = None,
    include: Optional[str] = None
) -> dict:
    """
    Search for a regex pattern in file contents, optionally filtering by directory and file pattern.

    Args:
        pattern: The regular expression pattern to search for.
        path: The directory to search in. Optional.
        include: File pattern to include in the search. Optional.

    Returns:
        dict: Contains 'files' (list of file paths with at least one match, sorted by modification time), or 'error' (str) if failed.
    """
    import os
    import subprocess
    import shlex
    cmd = ["rg", "--files-with-matches", pattern]
    if include:
        cmd.extend(["--glob", include])
    search_dir = path if path else os.getcwd()
    try:
        proc = subprocess.run(cmd, cwd=search_dir, capture_output=True, text=True)
        if proc.returncode not in (0, 1):
            return {"error": proc.stderr.strip()}
        files = proc.stdout.splitlines()
        files = sorted(files, key=lambda f: os.path.getmtime(os.path.join(search_dir, f)), reverse=True)
        files = [os.path.join(search_dir, f) for f in files]
        return {"files": files}
    except Exception as e:
        return {"error": str(e)}

def find_files(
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
    import glob
    search_dir = path if path else os.getcwd()
    try:
        full_pattern = os.path.join(search_dir, pattern)
        files = glob.glob(full_pattern, recursive=True)
        files = sorted(files, key=lambda f: os.path.getmtime(f), reverse=True)
        return {"files": files}
    except Exception as e:
        return {"error": str(e)}

def write_file(
    ctx: RunContext,
    file_path: str,
    content: str
) -> dict:
    """
    Write content to a file at an absolute path, overwriting if it exists.
    The caller must ensure that, if the file exists, it has been read in this session before calling this function.
    This function does not enforce session rules itself.
    If the file does not exist, it will be created.

    Args:
        file_path: Absolute path to the file to write.
        content: Content to write to the file.

    Returns:
        dict: Contains 'success' (bool), or 'error' (str) if failed.
    """
    import os
    if not os.path.isabs(file_path):
        return {"error": "file_path must be absolute"}
    try:
        with open(file_path, "w") as f:
            f.write(content)
        return {"success": True}
    except Exception as e:
        return {"error": str(e)}