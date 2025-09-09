#!/usr/bin/env python3
"""Simple CLI to chat with OpenAI's chat models."""
import os
import sys
import json
import subprocess
import glob
import shlex

# Rich for improved CLI layout and styling
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        sys.stderr.write("Please set the OPENAI_API_KEY environment variable.\n")
        sys.exit(1)

    from openai import OpenAI
    client = OpenAI(api_key=api_key)
except ImportError:
    sys.stderr.write("Missing dependency: install the OpenAI Python client with `pip install openai`\n")
    sys.exit(1)

def main():
    # prepare console UI
    console = Console()
    console.clear()
    console.rule("[bold red]Simple AI Chat CLI[/]")

    model = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")
    history = []

    # define a tool for executing shell commands via bash
    shell_tool = {
        "name": "bash",
        "description": "Run a bash command on the local system",
        "parameters": {
            "type": "object",
            "properties": {
                "cmd": {"type": "string", "description": "The bash command to execute"}
            },
            "required": ["cmd"],
        },
    }
    # define file operation tools
    list_files_tool = {
        "name": "list_files",
        "description": "List files in the current directory recursively",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    }
    read_file_tool = {
        "name": "read_file",
        "description": "Read and return the contents of a file",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file to read"},
            },
            "required": ["path"],
        },
    }
    edit_file_tool = {
        "name": "edit_file",
        "description": "Apply a unified diff to a single file",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file to patch"},
                "patch": {"type": "string", "description": "Unified diff to apply to the file"},
            },
            "required": ["path", "patch"],
        },
    }
    multi_edit_tool = {
        "name": "multi_edit",
        "description": "Apply a unified diff to multiple files",
        "parameters": {
            "type": "object",
            "properties": {
                "patch": {"type": "string", "description": "Combined unified diff for multiple files"},
            },
            "required": ["patch"],
        },
    }
    search_files_tool = {
        "name": "search_files",
        "description": "Search for a regex pattern in files (like grep)",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Regex pattern to search for"},
                "path": {"type": "string", "description": "Optional glob to filter files, e.g. '*.py'"},
            },
            "required": ["pattern"],
        },
    }
    find_files_tool = {
        "name": "find_files",
        "description": "Find files by glob pattern",
        "parameters": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Glob pattern to match files, e.g. '*.py'"},
            },
            "required": ["pattern"],
        },
    }
    tools = [
        shell_tool,
        list_files_tool,
        read_file_tool,
        edit_file_tool,
        multi_edit_tool,
        search_files_tool,
        find_files_tool,
    ]

    try:
        while True:
            try:
                prompt = Prompt.ask("[bold cyan]You[/]")
            except EOFError:
                console.print()
                break

            if not prompt or not prompt.strip():
                continue

            history.append({"role": "user", "content": prompt})
            # request assistant, allowing it to call our bash tool
            try:
                response = client.chat.completions.create(
                    model=model,
                    messages=history,
                    functions=tools,
                    function_call="auto",
                )
            except Exception as e:
                sys.stderr.write(f"Error communicating with OpenAI API: {e}\n")
                continue

            message = response.choices[0].message
            # if the assistant wants to call our bash tool, execute it and continue the conversation
            if getattr(message, "function_call", None):
                # determine which tool to call
                func_name = message.function_call.name
                try:
                    args = json.loads(message.function_call.arguments)
                except Exception:
                    args = {}
                # execute the corresponding tool
                if func_name == "bash":
                    cmd = args.get("cmd") or ""
                    result_proc = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                    func_response = json.dumps({
                        "stdout": result_proc.stdout,
                        "stderr": result_proc.stderr,
                        "returncode": result_proc.returncode,
                    })
                elif func_name == "list_files":
                    try:
                        proc = subprocess.run("rg --files", shell=True, capture_output=True, text=True)
                        files = proc.stdout.splitlines()
                        func_response = json.dumps({"files": files})
                    except Exception as e:
                        func_response = json.dumps({"error": str(e)})
                elif func_name == "read_file":
                    path = args.get("path", "")
                    try:
                        with open(path, "r") as f:
                            content = f.read()
                        func_response = json.dumps({"content": content})
                    except Exception as e:
                        func_response = json.dumps({"error": str(e)})
                elif func_name == "edit_file":
                    patch_text = args.get("patch", "")
                    proc = subprocess.run(["patch", "-p0"], input=patch_text, capture_output=True, text=True)
                    func_response = json.dumps({
                        "stdout": proc.stdout,
                        "stderr": proc.stderr,
                        "returncode": proc.returncode,
                    })
                elif func_name == "multi_edit":
                    patch_text = args.get("patch", "")
                    proc = subprocess.run(["patch", "-p0"], input=patch_text, capture_output=True, text=True)
                    func_response = json.dumps({
                        "stdout": proc.stdout,
                        "stderr": proc.stderr,
                        "returncode": proc.returncode,
                    })
                elif func_name == "search_files":
                    pattern = args.get("pattern", "")
                    path_glob = args.get("path", "")
                    cmd = f"rg {shlex.quote(pattern)}"
                    if path_glob:
                        cmd += f" --glob {shlex.quote(path_glob)}"
                    proc = subprocess.run(cmd, shell=True, capture_output=True, text=True)
                    matches = proc.stdout.splitlines()
                    func_response = json.dumps({"matches": matches, "stderr": proc.stderr})
                elif func_name == "find_files":
                    pattern = args.get("pattern", "")
                    try:
                        files = glob.glob(pattern, recursive=True)
                        func_response = json.dumps({"files": files})
                    except Exception as e:
                        func_response = json.dumps({"error": str(e)})
                else:
                    func_response = json.dumps({"error": f"Unknown function: {func_name}"})

                # display tool output to the user
                try:
                    resp_obj = json.loads(func_response)
                except json.JSONDecodeError:
                    console.print(f"Tool {func_name} returned non-JSON response: {func_response}", style="bold red")
                else:
                    console.rule(f"[magenta]Tool: {func_name} output[/]")
                    if resp_obj.get("stdout"):
                        console.print(resp_obj["stdout"], end="")
                    if resp_obj.get("stderr"):
                        console.print(resp_obj["stderr"], end="")
                    if "returncode" in resp_obj:
                        console.print(f"(exit code: {resp_obj['returncode']})", style="red")
                    if resp_obj.get("files") is not None:
                        for f in resp_obj["files"]:
                            console.print(f)
                    if resp_obj.get("matches") is not None:
                        for m in resp_obj["matches"]:
                            console.print(m)
                    if resp_obj.get("content") is not None:
                        console.print(Panel(resp_obj["content"], title="Content", padding=(1, 2)))
                    if resp_obj.get("error") is not None:
                        console.print(f"Error: {resp_obj['error']}", style="bold red")

                # add the function call and its result to the history
                history.append({"role": "assistant", "name": func_name, "content": message.function_call.arguments})
                history.append({"role": "function", "name": func_name, "content": func_response})

                # get a second response from the assistant with tool output
                try:
                    second_resp = client.chat.completions.create(model=model, messages=history)
                    reply = second_resp.choices[0].message.content
                except Exception as e:
                    sys.stderr.write(f"Error communicating with OpenAI API: {e}\n")
                    continue
            else:
                # normal assistant response
                reply = message.content

            history.append({"role": "assistant", "content": reply})
            # display assistant reply
            console.print(Panel(reply, title="[bold green]AI[/]", padding=(1, 2)))
    except KeyboardInterrupt:
        print("\nExiting.")

if __name__ == "__main__":
    main()
