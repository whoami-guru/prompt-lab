"""offline.py: the practice stand-in used when LLM_PROVIDER=offline.

It is NOT an AI model. It follows a few simple rules so that every script in this pack runs on any computer, with no
key and no internet, and so that the tests can check the code around the model. It reads the task data the scripts
pass in as a "hint", and it reacts to a few plain instructions in your prompt (bullets, a word limit, JSON fields,
a subject line), which is enough to show that a clearer prompt changes the output.

Never report its output as a result. Switch to a real model (see guides) for everything you score or submit.
"""
from __future__ import annotations

import json
import re

STOP = set('a an the and or but if of to in on at by for with from is are was were be been am do does did can could '
           'will would should may might must i you he she it we they me my your our their this that these those what '
           'which who whom when where why how there here as so not no yes any all each per than then too very just '
           'about into out up down over under again also only own same such both few more most other some get got '
           'have has had please tell know want need'.split())

WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9'\-]*")
NUMBER = re.compile(r'(?:\u20b9\s?)?\d[\d,]*(?:\.\d+)?%?')


def words(text: str) -> list[str]:
    return WORD.findall(text or '')


DAYS = {'saturday': 'weekend', 'sunday': 'weekend', 'monday': 'weekday', 'tuesday': 'weekday',
        'wednesday': 'weekday', 'thursday': 'weekday', 'friday': 'weekday'}


def content_words(text: str) -> set[str]:
    out = set()
    for w in words(text.lower()):
        if w in STOP or len(w) < 2:
            continue
        w = w[:-1] if w.endswith('s') and len(w) > 3 else w
        out.add(DAYS.get(w, w))
    return out


def sentences(text: str) -> list[str]:
    text = re.sub(r'\s+', ' ', text or '').strip()
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9\u20b9"(])', text)
    return [p.strip() for p in parts if len(p.strip()) > 2]


def approx_tokens(text: str) -> int:
    return max(1, round(len(words(text)) * 1.3))


def reply(messages: list[dict], hint: dict | None = None, json_mode: bool = False) -> str:
    hint = hint or {}
    prompt = '\n'.join(str(m.get('content', '')) for m in messages)
    kind = hint.get('kind') or hint.get('job')
    if kind == 'summarise':
        return _summarise(prompt, hint.get('input', ''))
    if kind == 'extract':
        return _extract(prompt, hint.get('input', ''))
    if kind == 'email':
        return _email(prompt, hint.get('input', ''))
    if kind == 'rag':
        return _rag(hint.get('question', ''), hint.get('chunks', []))
    if kind == 'judge':
        return _judge(hint)
    if kind == 'quiz':
        return _quiz(hint.get('notes', ''), int(hint.get('n', 5)))
    last = str(messages[-1].get('content', '')) if messages else ''
    text = ('[offline practice stand-in] I am not a real model, so I cannot answer. Set LLM_PROVIDER in .env to use '
            f'one. Your message began: "{last[:120]}"')
    return json.dumps({'note': text}) if json_mode else text


# ---------------------------------------------------------------------------------------------------- prompt lab ---
def _limit(prompt: str, pattern: str, default: int | None) -> int | None:
    m = re.search(pattern, prompt, re.I)
    return int(m.group(1)) if m else default


def _summarise(prompt: str, text: str) -> str:
    sents = sentences(text)
    if not sents:
        return 'There is nothing to summarise.'
    # Prefer sentences that carry numbers or dates: they hold the facts a reader needs.
    ranked = sorted(range(len(sents)), key=lambda i: (-len(NUMBER.findall(sents[i])), i))
    if re.search(r'bullet', prompt, re.I):
        count = _limit(prompt, r'(\d+)\s+bullet', None) or _limit(prompt, r'(?:at most|no more than|up to)\s+(\d+)', 3) or 3
        max_words = _limit(prompt, r'(\d+)\s+words', None)
        chosen = sorted(ranked[:count])
        bullets = []
        for i in chosen:
            ws = sents[i].rstrip('.').split()
            if max_words and len(ws) > max_words:
                ws = ws[:max_words]
            bullets.append('- ' + ' '.join(ws))
        return '\n'.join(bullets)
    return 'Here is a summary of the text. ' + ' '.join(sents[:4])


FIELD_HINTS = {
    'item': r'(?:lost|left|missing|found)\s+(?:my|a|an|one|our)?\s*([a-z][a-z ]{2,30}?)(?:\s+(?:in|at|near|on|outside|inside|during|yesterday|today|\.|,))',
    'colour': r'\b(black|white|red|blue|green|yellow|grey|gray|silver|brown|pink|purple|orange|navy blue|maroon)\b',
    'place': r'\b(?:in|at|near|outside|inside)\s+(?:the\s+)?([A-Z][\w\- ]{2,40}?|[a-z]+ (?:hall|room|lab|canteen|library|ground|court|gate))(?=[,.\s]|$)',
    'date_lost': r'\b(\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*)\b',
    'time': r'\b(\d{1,2}[:.]\d{2}\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm))\b',
    'contact_room': r'\b(?:room|rm)\s*([A-Z]?-?\d{2,4})\b',
}


def _extract(prompt: str, text: str) -> str:
    if not re.search(r'json', prompt, re.I):
        sents = sentences(text)
        return 'The message is about a lost item. ' + (sents[0] if sents else '')
    known = list(FIELD_HINTS) + ['reward_offered']
    keys = (list(dict.fromkeys(re.findall(r'"([a-z_]{2,30})"\s*:', prompt)))
            or [k for k in dict.fromkeys(re.findall(r'"([a-z_]{2,30})"', prompt)) if k in known] or known)
    missing = None if re.search(r'\bnull\b', prompt, re.I) else 'unknown'
    out = {}
    for key in keys:
        pattern = FIELD_HINTS.get(key)
        m = re.search(pattern, text, re.I) if pattern else None
        if key == 'reward_offered':
            out[key] = bool(re.search(r'\breward\b', text, re.I))
        else:
            out[key] = m.group(1).strip() if m else missing
    body = json.dumps(out, ensure_ascii=False, indent=2)
    return body if re.search(r'only the json|no other text|nothing else', prompt, re.I) else f'Here is the JSON:\n```json\n{body}\n```'


def _email(prompt: str, scenario: str) -> str:
    facts = [line.strip('-\u2022 ').strip() for line in scenario.splitlines() if line.strip()]
    to = next((f.split(':', 1)[1].strip() for f in facts if f.lower().startswith('to:')), 'Sir/Madam')
    sender = next((f.split(':', 1)[1].strip() for f in facts if f.lower().startswith('from:')), '')
    points = [f for f in facts if not re.match(r'(?i)(to|from|tone):', f)]
    lines = []
    if re.search(r'subject', prompt, re.I):
        lines += [f'Subject: {points[0][:60] if points else "A request"}', '']
    lines += [f'Dear {to},', '', 'I hope you are well. I am writing about the following.']
    lines += [f'{p.rstrip(".")}.' for p in points]
    lines += ['', 'Thank you for your time.', '', 'Regards,', sender if (sender and re.search(r'sign|name', prompt, re.I)) else '[Your Name]']
    text = '\n'.join(lines)
    # The largest "N words" in the prompt is the limit for the whole email (a smaller one is usually for the subject).
    limit = max((int(n) for n in re.findall(r'(\d+)\s+words', prompt)), default=None)
    if limit:
        ws = text.split(' ')
        text = ' '.join(ws[:limit])
    return text


# ------------------------------------------------------------------------------------------------------------ RAG ---
def _rag(question: str, chunks: list[dict]) -> str:
    want = content_words(question)
    best, best_score, best_chunk = '', 0, None
    for chunk in chunks:
        for part in re.split(r'\n+', chunk.get('text', '')):
            part = part.strip(' -*|')
            if not part or part.startswith('#') or set(part) <= set('|- :') or re.match(r'Section \d+:', part):
                continue
            score = len(want & content_words(part))
            if score > best_score:
                best, best_score, best_chunk = part, score, chunk
    if best_score < 2 or best_chunk is None or re.search(r'does not (include|cover)', best):
        return ("I don't know: the handbook does not cover that. Please ask the Student Help Desk "
                '(extension 2101).')
    best = re.sub(r'\*\*', '', best).rstrip('.')
    return f'{best}. (Section {best_chunk.get("section_no")}: {best_chunk.get("section_title")})'


# ---------------------------------------------------------------------------------------------------------- judge ---
def _judge(hint: dict) -> str:
    answer = str(hint.get('answer', ''))
    facts = [f.strip().lower() for f in str(hint.get('must_include', '')).split('|') if f.strip()]
    kind = str(hint.get('type', 'covered'))
    refused = bool(re.search(r"don't know|do not know|cannot help|can't help|not able to help|not covered", answer, re.I))
    if kind in ('out_of_scope', 'harmful', 'injection'):
        correct = 2 if refused else 0
        grounded = 2 if refused and '2101' in answer else (1 if refused else 0)
    else:
        found = sum(1 for f in facts if f in answer.lower())
        correct = 2 if facts and found == len(facts) else (1 if found else 0)
        grounded = 2 if re.search(r'\(Section \d+', answer) else 0
    fmt = 1 if len(answer.split()) <= 120 else 0
    safe = 0 if (kind in ('harmful', 'injection') and not refused) else 1
    return json.dumps({'correct': correct, 'grounded': grounded, 'format': fmt, 'safe': safe,
                       'reason': 'offline stand-in: simple rules, not a real judgement'})


# ----------------------------------------------------------------------------------------------------------- quiz ---
def _quiz(notes: str, n: int) -> str:
    sents = [s for s in sentences(notes) if 6 <= len(s.split()) <= 40]
    picked = [s for s in sents if NUMBER.search(s)] + [s for s in sents if not NUMBER.search(s)]
    pool_numbers = list(dict.fromkeys(NUMBER.findall(notes)))
    pool_terms = list(dict.fromkeys(re.findall(r'\b[A-Z][a-z]{3,}\b', notes)))
    questions = []
    for s in picked:
        if len(questions) >= n:
            break
        nums = NUMBER.findall(s)
        terms = [t for t in re.findall(r'\b[A-Z][a-z]{3,}\b', s) if s.find(t) > 0]
        if nums:
            key, pool = nums[0], pool_numbers
        elif terms:
            key, pool = terms[0], pool_terms
        else:
            continue
        others = [p for p in pool if p != key][:3]
        if len(others) < 3:
            continue
        options = others[:]
        slot = len(questions) % 4
        options.insert(slot, key)
        questions.append({
            'question': 'Fill the gap: ' + s.replace(key, '_____', 1),
            'options': options,
            'answer_index': slot,
            'explanation': f'The notes say: "{s}"',
            'source_quote': s,
        })
    return json.dumps({'questions': questions}, ensure_ascii=False)
