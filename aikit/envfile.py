"""envfile.py: reads settings from a .env file into os.environ, so keys never have to be written in the code.

A .env file holds one setting per line:
    LLM_PROVIDER=groq
    GROQ_API_KEY=paste-your-key-here      (keep this file out of Git: .gitignore already lists .env)
Lines starting with # are notes. Settings that are already set in the terminal or by the host win over the file.
"""
from __future__ import annotations

import os
from pathlib import Path


def find_env_file(start: Path | None = None) -> Path | None:
    """The nearest .env in this folder or up to three folders above it."""
    folder = (start or Path.cwd()).resolve()
    for candidate in [folder, *list(folder.parents)[:3]]:
        path = candidate / '.env'
        if path.is_file():
            return path
    return None


def parse_env(text: str) -> dict[str, str]:
    values = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        if line.startswith('export '):
            line = line[len('export '):].strip()
        name, _, value = line.partition('=')
        name, value = name.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        elif value.startswith('#'):  # NAME=   # a note  -> an empty value, not the note
            value = ''
        elif ' #' in value:
            value = value.split(' #', 1)[0].rstrip()
        if name:
            values[name] = value
    return values


def load_env(path: Path | str | None = None) -> Path | None:
    """Loads the .env file (if there is one) without overwriting settings that already exist. Returns its path."""
    env_path = Path(path) if path else find_env_file()
    if not env_path or not env_path.is_file():
        return None
    for name, value in parse_env(env_path.read_text(encoding='utf-8-sig')).items():
        if name not in os.environ:
            os.environ[name] = value
    return env_path
