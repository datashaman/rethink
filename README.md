# Rethink CLI

A command-line interface for interacting with Claude and other AI models to assist with software engineering tasks.

## Requirements

- Python 3.12 or later
- uv

## Usage

Install dependencies:
```bash
uv sync
```

Copy `.env.example` to `.env` and set your Anthropic API key.

Run the chat CLI:
```bash
python -m rethink.main
```