"""llm.py: one small, dependable way to call a language model, whichever free option you use.

    from aikit.llm import Model
    model = Model()                      # reads LLM_PROVIDER, LLM_MODEL and the key from .env
    reply = model.chat([{'role': 'user', 'content': 'Say hello in five words.'}])
    print(reply.text, reply.output_tokens, reply.seconds)

Providers (LLM_PROVIDER in .env):
    offline    The practice stand-in: no key, no internet, NOT an AI (see offline.py). For checking that code runs.
    gemini     Google AI Studio's Gemini API (free tier). Key: GEMINI_API_KEY.
    groq       Groq (free tier). Key: GROQ_API_KEY.
    ollama     Ollama on your own computer (free, no key). Optional: OLLAMA_HOST.
    lmstudio   LM Studio's local server on your own computer (free, no key). Optional: LMSTUDIO_URL.
    openai     Any server that speaks the OpenAI chat format: set LLM_BASE_URL (and LLM_API_KEY if it needs one).

Only the Python standard library is used. Keys are read from the environment and never printed.
"""
from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from . import offline
from .envfile import load_env

GEMINI_URL = 'https://generativelanguage.googleapis.com/v1beta'
GROQ_URL = 'https://api.groq.com/openai/v1'

# Models change often. These were current on 7 Dec 2026; set LLM_MODEL in .env to choose another.
DEFAULT_MODEL = {
    'offline': 'practice-stand-in',
    'gemini': 'gemini-3.5-flash-lite',
    'groq': 'openai/gpt-oss-20b',
}
DEFAULT_EMBED_MODEL = {
    'gemini': 'gemini-embedding-001',
    'ollama': 'embeddinggemma',
}
KEY_NAMES = {'gemini': 'GEMINI_API_KEY', 'groq': 'GROQ_API_KEY', 'openai': 'LLM_API_KEY'}
PROVIDERS = ('offline', 'gemini', 'groq', 'ollama', 'lmstudio', 'openai')
RETRY_STATUS = {429, 500, 502, 503, 504}


class LLMError(Exception):
    """A problem talking to the model, with a message a person can act on. kind: setup, auth, not_found, limit,
    bad_request, blocked, network, server or other."""

    def __init__(self, message: str, kind: str = 'other', status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


@dataclass
class Reply:
    text: str
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    seconds: float = 0.0
    finish: str = ''
    raw: dict = field(default_factory=dict, repr=False)


def _number(name: str, default):
    value = os.environ.get(name, '').strip()
    if not value:
        return default
    try:
        return float(value) if '.' in value else int(value)
    except ValueError:
        raise LLMError(f'{name} must be a number, not "{value}"', 'setup') from None


class Model:
    """A chat model (and, where the provider has one, an embedding model)."""

    def __init__(self, provider: str | None = None, model: str | None = None, *, temperature: float | None = None,
                 max_tokens: int | None = None, timeout: float | None = None, retries: int = 2, env_file=None):
        load_env(env_file)
        self.provider = (provider or os.environ.get('LLM_PROVIDER') or 'offline').strip().lower()
        if self.provider not in PROVIDERS:
            raise LLMError(f'LLM_PROVIDER "{self.provider}" is not one of: {", ".join(PROVIDERS)}', 'setup')
        self.model = (model or os.environ.get('LLM_MODEL') or DEFAULT_MODEL.get(self.provider, '')).strip()
        if self.provider == 'ollama' and not self.model:
            raise LLMError('Set LLM_MODEL to a model you pulled with Ollama (run "ollama list" to see their names).', 'setup')
        # None means "use the provider's default". Some new models work best at their default temperature.
        self.temperature = temperature if temperature is not None else _number('LLM_TEMPERATURE', None)
        self.max_tokens = int(max_tokens or _number('LLM_MAX_TOKENS', 2048))
        self.timeout = float(timeout or _number('LLM_TIMEOUT', 90))
        self.retries = retries
        self.reasoning_effort = os.environ.get('LLM_REASONING_EFFORT', '').strip() or None
        key_name = KEY_NAMES.get(self.provider)
        self._key = os.environ.get(key_name, '').strip() if key_name else ''
        if self.provider in ('gemini', 'groq') and not self._key:
            raise LLMError(f'{key_name} is not set. Put it in .env (never in the code) - see guides/start-with-a-free-model.md.', 'setup')
        if self.provider == 'ollama':
            self.base_url = os.environ.get('OLLAMA_HOST', 'http://localhost:11434').rstrip('/')
            if not self.base_url.startswith('http'):
                self.base_url = 'http://' + self.base_url
        elif self.provider == 'lmstudio':
            self.base_url = os.environ.get('LMSTUDIO_URL', 'http://localhost:1234/v1').rstrip('/')
        elif self.provider == 'openai':
            self.base_url = os.environ.get('LLM_BASE_URL', '').rstrip('/')
            if not self.base_url:
                raise LLMError('LLM_PROVIDER=openai needs LLM_BASE_URL (for example http://localhost:1234/v1).', 'setup')
        elif self.provider == 'groq':
            self.base_url = os.environ.get('GROQ_BASE_URL', GROQ_URL).rstrip('/')
        elif self.provider == 'gemini':
            self.base_url = os.environ.get('GEMINI_BASE_URL', GEMINI_URL).rstrip('/')
        else:
            self.base_url = ''

    @property
    def name(self) -> str:
        return f'{self.provider}:{self.model or "loaded-model"}'

    def describe(self) -> str:
        """Settings to print or log. The key is never included."""
        temp = 'provider default' if self.temperature is None else self.temperature
        return f'{self.name} (temperature {temp}, max {self.max_tokens} output tokens)'

    # ------------------------------------------------------------------------------------------------- chat ---
    def chat(self, messages: list[dict], *, json_mode: bool = False, temperature: float | None = None,
             max_tokens: int | None = None, hint: dict | None = None) -> Reply:
        """messages: [{'role': 'system'|'user'|'assistant', 'content': '...'}]. json_mode asks for a JSON reply where
        the provider supports it (still check the result). hint is read only by the offline stand-in."""
        if not messages or not all(isinstance(m, dict) and m.get('content') is not None for m in messages):
            raise LLMError('messages must be a list of {"role": ..., "content": ...}', 'bad_request')
        temp = self.temperature if temperature is None else temperature
        limit = int(max_tokens or self.max_tokens)
        start = time.perf_counter()
        if self.provider == 'offline':
            text = offline.reply(messages, hint, json_mode)
            words = ' '.join(str(m['content']) for m in messages)
            return Reply(text, 'offline', self.model, offline.approx_tokens(words), offline.approx_tokens(text),
                         round(time.perf_counter() - start, 3), 'stop')
        if self.provider == 'gemini':
            reply = self._gemini_chat(messages, json_mode, temp, limit)
        elif self.provider == 'ollama':
            reply = self._ollama_chat(messages, json_mode, temp, limit)
        else:
            reply = self._openai_chat(messages, json_mode, temp, limit)
        reply.seconds = round(time.perf_counter() - start, 3)
        return reply

    def ask(self, prompt: str, system: str | None = None, **kwargs) -> Reply:
        messages = ([{'role': 'system', 'content': system}] if system else []) + [{'role': 'user', 'content': prompt}]
        return self.chat(messages, **kwargs)

    def _gemini_chat(self, messages, json_mode, temp, limit) -> Reply:
        system = '\n\n'.join(m['content'] for m in messages if m['role'] == 'system')
        contents = [{'role': 'model' if m['role'] == 'assistant' else 'user', 'parts': [{'text': str(m['content'])}]}
                    for m in messages if m['role'] != 'system']
        config = {'maxOutputTokens': limit}
        if temp is not None:
            config['temperature'] = temp
        if json_mode:
            config['responseMimeType'] = 'application/json'
        body = {'contents': contents, 'generationConfig': config}
        if system:
            body['systemInstruction'] = {'parts': [{'text': system}]}
        data = self._post(f'{self.base_url}/models/{self.model}:generateContent', body, {'x-goog-api-key': self._key})
        candidates = data.get('candidates') or []
        if not candidates:
            reason = (data.get('promptFeedback') or {}).get('blockReason', 'no answer')
            raise LLMError(f'Gemini returned no answer ({reason}). Rephrase the request.', 'blocked')
        first = candidates[0]
        parts = (first.get('content') or {}).get('parts') or []
        text = ''.join(p.get('text', '') for p in parts if not p.get('thought'))
        finish = first.get('finishReason', '')
        if not text and finish in ('SAFETY', 'PROHIBITED_CONTENT', 'BLOCKLIST', 'RECITATION'):
            raise LLMError(f'Gemini blocked the answer ({finish}).', 'blocked')
        usage = data.get('usageMetadata') or {}
        return Reply(text, 'gemini', self.model, usage.get('promptTokenCount'), usage.get('candidatesTokenCount'),
                     finish=finish, raw=data)

    def _ollama_chat(self, messages, json_mode, temp, limit) -> Reply:
        options = {'num_predict': limit}
        if temp is not None:
            options['temperature'] = temp
        body = {'model': self.model, 'messages': messages, 'stream': False, 'options': options}
        if json_mode:
            body['format'] = 'json'
        data = self._post(f'{self.base_url}/api/chat', body, {})
        text = (data.get('message') or {}).get('content', '')
        return Reply(text, 'ollama', data.get('model', self.model), data.get('prompt_eval_count'), data.get('eval_count'),
                     finish=data.get('done_reason', ''), raw=data)

    def _openai_chat(self, messages, json_mode, temp, limit) -> Reply:
        body = {'messages': messages, 'max_tokens': limit}
        if self.model:
            body['model'] = self.model
        if self.reasoning_effort:  # Groq, LM Studio and many OpenAI-style servers accept it
            body['reasoning_effort'] = self.reasoning_effort
        if self.provider == 'groq':
            body['max_completion_tokens'] = body.pop('max_tokens')
            if json_mode:
                body['response_format'] = {'type': 'json_object'}
        elif json_mode and self.provider == 'openai' and os.environ.get('LLM_JSON_MODE', '').lower() in ('1', 'true', 'yes'):
            body['response_format'] = {'type': 'json_object'}
        if temp is not None:
            body['temperature'] = temp
        headers = {'Authorization': f'Bearer {self._key}'} if self._key else {}
        data = self._post(f'{self.base_url}/chat/completions', body, headers)
        choices = data.get('choices') or []
        if not choices:
            raise LLMError('The server answered without any choices. Check LLM_MODEL and the server log.', 'server')
        message = choices[0].get('message') or {}
        text = message.get('content') or ''
        finish = choices[0].get('finish_reason', '')
        if not text and finish == 'length':
            raise LLMError('The model used up its output tokens before answering (reasoning models think first). '
                           'Raise LLM_MAX_TOKENS, or set LLM_REASONING_EFFORT (low on Groq, none in LM Studio).', 'bad_request')
        usage = data.get('usage') or {}
        return Reply(text, self.provider, data.get('model', self.model), usage.get('prompt_tokens'),
                     usage.get('completion_tokens'), finish=finish, raw=data)

    # ------------------------------------------------------------------------------------------- embeddings ---
    def embed(self, texts: list[str], *, kind: str = 'document', model: str | None = None) -> list[list[float]]:
        """One vector per text. kind is 'document' (what you store) or 'query' (what a user asks)."""
        texts = [str(t) for t in texts]
        name = model or os.environ.get('EMBED_MODEL') or DEFAULT_EMBED_MODEL.get(self.provider, '')
        if self.provider == 'offline':
            raise LLMError('The offline stand-in has no embeddings: use EMBED_PROVIDER=tfidf, gemini, ollama, lmstudio or openai.', 'setup')
        if self.provider == 'groq':
            raise LLMError('Groq has no embedding models. Use EMBED_PROVIDER=tfidf, gemini, ollama or lmstudio.', 'setup')
        if not name and self.provider in ('ollama', 'lmstudio', 'openai'):
            raise LLMError('Set EMBED_MODEL to an embedding model your server has (for example embeddinggemma in Ollama).', 'setup')
        out: list[list[float]] = []
        for start in range(0, len(texts), 64):
            batch = texts[start:start + 64]
            if self.provider == 'gemini':
                task = 'RETRIEVAL_QUERY' if kind == 'query' else 'RETRIEVAL_DOCUMENT'
                dims = int(os.environ.get('EMBED_DIMENSIONS', '768'))
                body = {'requests': [{'model': f'models/{name}', 'content': {'parts': [{'text': t}]}, 'taskType': task,
                                      'outputDimensionality': dims} for t in batch]}
                data = self._post(f'{self.base_url}/models/{name}:batchEmbedContents', body, {'x-goog-api-key': self._key})
                out += [e.get('values', []) for e in data.get('embeddings', [])]
            elif self.provider == 'ollama':
                data = self._post(f'{self.base_url}/api/embed', {'model': name, 'input': batch}, {})
                out += data.get('embeddings', [])
            else:
                headers = {'Authorization': f'Bearer {self._key}'} if self._key else {}
                data = self._post(f'{self.base_url}/embeddings', {'model': name, 'input': batch}, headers)
                rows = sorted(data.get('data', []), key=lambda d: d.get('index', 0))
                out += [r.get('embedding', []) for r in rows]
        if len(out) != len(texts) or not all(out):
            raise LLMError(f'Asked for {len(texts)} embeddings and got {len(out)}. Check EMBED_MODEL.', 'server')
        return out

    # ---------------------------------------------------------------------------------------------- transport ---
    def _post(self, url: str, body: dict, headers: dict) -> dict:
        payload = json.dumps(body).encode('utf-8')
        attempt = 0
        while True:
            attempt += 1
            request = urllib.request.Request(url, data=payload, method='POST',
                                             headers={'Content-Type': 'application/json', 'User-Agent': 'edvyro-genai-pack',
                                                      **headers})
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read().decode('utf-8') or '{}')
            except urllib.error.HTTPError as err:
                detail = _error_detail(err)
                wait = _retry_after(err)
                if err.code in RETRY_STATUS and attempt <= self.retries and (wait is None or wait <= 30):
                    time.sleep(wait if wait is not None else 2 * attempt)
                    continue
                raise _http_error(err.code, detail, self) from None
            except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as err:
                reason = getattr(err, 'reason', err)
                timed_out = isinstance(reason, (socket.timeout, TimeoutError))
                # A local server that timed out is still busy with the same request: asking again only waits longer.
                if timed_out and attempt <= self.retries and self.provider not in ('ollama', 'lmstudio'):
                    continue
                if timed_out:
                    raise LLMError(f'{self.name} did not answer within {self.timeout:g} seconds. A large model on your '
                                   'own computer, a model that thinks before answering, or a slow network: raise '
                                   'LLM_TIMEOUT (for example to 300), and for a model that thinks first set '
                                   'LLM_REASONING_EFFORT (none in LM Studio, low on Groq).', 'network') from None
                where = self.base_url or url
                hint = ' Is Ollama running? Start it, then try again.' if self.provider == 'ollama' else (
                    ' Is the LM Studio server started (Developer tab, or "lms server start")?' if self.provider == 'lmstudio' else '')
                raise LLMError(f'Could not reach {where}: {reason}.{hint}', 'network') from None
            except json.JSONDecodeError:
                raise LLMError('The server answered with something that is not JSON. Check the base address.', 'server') from None


def _error_detail(err: urllib.error.HTTPError) -> str:
    try:
        data = json.loads(err.read().decode('utf-8', 'replace') or '{}')
    except (json.JSONDecodeError, OSError):
        return ''
    error = data.get('error') if isinstance(data, dict) else None
    if isinstance(error, dict):
        return str(error.get('message', ''))[:300]
    return str(error or '')[:300]


def _retry_after(err: urllib.error.HTTPError) -> float | None:
    value = err.headers.get('retry-after') if err.headers else None
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _http_error(status: int, detail: str, model: Model) -> LLMError:
    said = f' The server said: {detail}' if detail else ''
    if status in (401, 403):
        return LLMError(f'The key was refused ({status}). Check {KEY_NAMES.get(model.provider, "the key")} in .env, '
                        f'or make a new key.{said}', 'auth', status)
    if status == 404:
        return LLMError(f'Not found (404): is LLM_MODEL "{model.model}" a model this provider has?{said}', 'not_found', status)
    if status == 429:
        return LLMError(f'The free limit is used up for now (429). Wait a minute (or until tomorrow for a daily limit), '
                        f'or switch to another model or provider.{said}', 'limit', status)
    if status == 400:
        return LLMError(f'The request was refused (400).{said}', 'bad_request', status)
    if status >= 500:
        return LLMError(f'The provider had a problem ({status}). Try again in a minute.{said}', 'server', status)
    return LLMError(f'Unexpected answer {status}.{said}', 'other', status)
