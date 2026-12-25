"""aikit: the small toolkit every task in this pack uses to talk to a language model.

    from aikit import Model
    print(Model().ask('Say hello in five words.').text)

llm.py      calls Gemini, Groq, Ollama, LM Studio or any OpenAI-style server (standard library only)
offline.py  the practice stand-in for LLM_PROVIDER=offline (not an AI: it only lets the code run without a key)
envfile.py  reads .env so keys stay out of the code
jsonutil.py finds JSON in a reply and checks it against a simple schema
"""
from .envfile import load_env
from .jsonutil import JSONNotFound, check_schema, extract_json
from .llm import LLMError, Model, Reply

__all__ = ['Model', 'Reply', 'LLMError', 'load_env', 'extract_json', 'check_schema', 'JSONNotFound']
__version__ = '2026.12'
