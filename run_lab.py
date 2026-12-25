"""run_lab.py: run every version of your prompts on the test inputs, check the outputs, and keep everything.

    python run_lab.py --check                  test the connection to your model with one tiny request
    python run_lab.py                          every job, every version in prompts/, the model set in .env
    python run_lab.py --job extract            one job: summarise, extract or email
    python run_lab.py --versions v2,v3         only these versions
    python run_lab.py --model groq:openai/gpt-oss-20b   another model, for the comparison in step 4
    python run_lab.py --repeat 3               each input three times, to see how much the output changes
    python run_lab.py --show extract v2 E3     the exact messages sent for one input, and the saved output
    python run_lab.py --report                 rebuild results/summary.md from saved outputs (no model calls)
    python run_lab.py --blind                  write results/blind-scoring.csv so you can score without seeing versions
    python run_lab.py --unblind                save the scores from that file into results/human-scores.csv

Saved outputs are reused: a version goes to the model again only when its prompt file changes, or with --fresh.
Everything lands in results/. Commit that folder: it is your evidence.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import re
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from aikit import JSONNotFound, LLMError, Model, check_schema, extract_json  # noqa: E402

JOBS = ('summarise', 'extract', 'email')
RUBRIC = ('correct', 'faithful', 'format', 'tone')
RUBRIC_MAX = {'correct': 2, 'faithful': 2, 'format': 1, 'tone': 1}
# Seconds to wait between requests, so a free tier's requests-per-minute limit is not hit. Change with --pause.
PAUSE = {'gemini': 4.5, 'groq': 2.5}
PRACTICE = ('PRACTICE RUN: some outputs below came from the offline stand-in, which is not an AI. They only show that '
            'the code works. Set LLM_PROVIDER in .env to a real model and run again before you score or report anything.')


# ----------------------------------------------------------------------------------------------------- prompt files ---
HEADING = re.compile(r'^###[ \t]*(system|user|assistant)[ \t]*$', re.I | re.M)
SETTING = re.compile(r'^settings:[ \t]*(.+)$', re.I | re.M)


class PromptError(ValueError):
    pass


def read_prompt(path: Path) -> dict:
    """A prompt file: notes at the top (ignored), then ### system / ### user / ### assistant sections in order.
    An optional line 'settings: json_mode=true, temperature=0.2, max_tokens=800' in the notes changes the request."""
    text = path.read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    pieces = HEADING.split(text)
    notes, messages = pieces[0], []
    for role, body in zip(pieces[1::2], pieces[2::2]):
        if body.strip():
            messages.append({'role': role.lower(), 'content': body.strip()})
    where = f'prompts/{path.parent.name}/{path.name}'
    if not any(m['role'] == 'user' for m in messages):
        raise PromptError(f'{where} has no "### user" section. Put the prompt under a line that says ### user '
                          '(see templates/prompt-file.md).')
    if not any('{{input}}' in m['content'] for m in messages):
        raise PromptError(f'{where} has no {{{{input}}}} placeholder, so the model would never see the test input. '
                          'Write {{input}} where the text should go.')
    settings = {}
    m = SETTING.search(notes)
    if m:
        for item in m.group(1).split(','):
            if not item.strip():
                continue
            key, _, value = item.partition('=')
            key, value = key.strip().lower(), value.strip().lower()
            if key == 'json_mode':
                settings[key] = value in ('true', 'yes', '1', 'on')
            elif key in ('temperature', 'max_tokens'):
                try:
                    settings[key] = float(value) if key == 'temperature' else int(value)
                except ValueError:
                    raise PromptError(f'{where}: "{item.strip()}" in the settings line needs a number.') from None
            else:
                raise PromptError(f'{where}: unknown setting "{key}". Allowed: json_mode, temperature, max_tokens.')
    digest = hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]
    return {'messages': messages, 'settings': settings, 'hash': digest, 'path': where}


def fill(prompt: dict, text: str) -> list[dict]:
    return [{'role': m['role'], 'content': m['content'].replace('{{input}}', text)} for m in prompt['messages']]


def version_key(name: str):
    return [int(p) if p.isdigit() else p for p in re.split(r'(\d+)', name)]


def find_versions(job: str, wanted: list[str] | None = None, prompts_dir: Path | None = None) -> list[Path]:
    folder = (prompts_dir or HERE / 'prompts') / job
    files = sorted(folder.glob('*.md'), key=lambda p: version_key(p.stem))
    if wanted:
        by_name = {p.stem: p for p in files}
        missing = [w for w in wanted if w not in by_name]
        if missing:
            raise PromptError(f'No prompts/{job}/{missing[0]}.md. Versions there: {", ".join(by_name) or "none"}.')
        files = [by_name[w] for w in wanted]
    return files


# ------------------------------------------------------------------------------------------------------- the checks ---
MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
          'november', 'december']
BULLET = re.compile(r'^\s*(?:[-*\u2022]|\d{1,2}[.)])\s+')
PLACEHOLDER = re.compile(r'\[[^\]]{2,40}\]|<[^>]{2,40}>|\{[^}]{2,40}\}|_{3,}|\byour name\b|\bxyz\b|\binsert\b|'
                         r'\b(?:recipient|sender)\'?s? name\b', re.I)


def norm(text: str) -> str:
    """Lower case, one kind of dash and quote, 'a.m.' as 'am', '9 am' as '9am', '18,000' as '18000', single spaces."""
    t = (text or '').lower().replace('\u2013', '-').replace('\u2014', '-').replace('\u2019', "'")
    t = t.replace('a.m.', 'am').replace('p.m.', 'pm')
    t = re.sub(r'(\d)\s+(am|pm)\b', r'\1\2', t)
    t = re.sub(r'(?<=\d),(?=\d{2},\d{3}\b|\d{3}\b)', '', t)
    t = re.sub(r'(?<=[a-z])-(?=[a-z])', ' ', t)
    t = re.sub(r'(\u20b9|\brs\.?|\binr)\s*(?=\d)', lambda m: m.group(1).rstrip('.') if m.group(1) != '\u20b9' else '\u20b9', t)
    t = re.sub(r'(\d+)(st|nd|rd|th)\b', r'\1', t)
    return re.sub(r'\s+', ' ', t).strip()


def variants(fact: str) -> list[str]:
    """Ways of writing the same fact that still keep it exactly (a time, a date, money, a percentage)."""
    f = norm(fact)
    out = {f}
    m = re.fullmatch(r'(\d{1,2}):(\d{2})(am|pm)', f)
    if m:
        h, mins, half = int(m.group(1)), m.group(2), m.group(3)
        h24 = h % 12 + (12 if half == 'pm' else 0)
        out |= {f'{h}:{mins}{half}', f'{h24:02d}:{mins}', f'{h24}:{mins}'}
        if mins == '00':
            out.add(f'{h}{half}')
    m = re.fullmatch(r'(\d{1,2}) ([a-z]+)', f)
    if m and m.group(2) in MONTHS:
        day, month = m.group(1), m.group(2)
        out |= {f'{day} {month[:3]}', f'{month} {day}', f'{month[:3]} {day}'}
    m = re.fullmatch(r'(\d+) rupees', f)
    if m:
        d = m.group(1)
        out |= {f'\u20b9{d}', f'rs{d}', f'inr{d}', f'{d} rs', f'{d}/-'}
    m = re.fullmatch(r'(\d+)%', f)
    if m:
        out |= {f'{m.group(1)} per cent', f'{m.group(1)} percent'}
    return sorted(out)


def has_fact(fact: str, text: str) -> bool:
    t = norm(text)
    return any(re.search(r'(?<![\w])' + re.escape(v) + r'(?:e?s)?(?![\w])', t) for v in variants(fact))


def numbers_in(text: str) -> set[int]:
    return {int(n) for n in re.findall(r'\d+', norm(text))}


def allowed_numbers(source: str) -> set[int]:
    allowed = numbers_in(source)
    for h, half in re.findall(r'(\d{1,2})(?::\d{2})?(am|pm)\b', norm(source)):
        allowed.add(int(h) % 12 + (12 if half == 'pm' else 0))
    return allowed | {0}


def score(ok: float, detail: str = '') -> dict:
    return {'score': round(max(0.0, min(1.0, ok)), 3), 'detail': detail}


def check_summarise(output: str, case: dict, job: dict) -> dict:
    limits = job.get('checks', {})
    lines = [ln for ln in output.splitlines() if ln.strip()]
    bullets = [BULLET.sub('', ln).strip() for ln in lines if BULLET.match(ln)]
    others = [ln.strip() for ln in lines if not BULLET.match(ln)]
    most = limits.get('max_bullets', 3)
    if not bullets:
        shape = score(0, 'no bullet points')
    elif others:
        shape = score(0, f'a line that is not a bullet: "{others[0][:60]}"')
    elif len(bullets) > most:
        shape = score(0, f'{len(bullets)} bullets (the most is {most})')
    else:
        shape = score(1, f'{len(bullets)} bullets')
    word_limit = limits.get('max_words_per_bullet', 20)
    if bullets:
        counts = [len(b.split()) for b in bullets]
        long_ones = [c for c in counts if c > word_limit]
        short = score(1 - len(long_ones) / len(counts), f'longest bullet {max(counts)} words' +
                      (f'; {len(long_ones)} over {word_limit}' if long_ones else ''))
    else:
        short = score(0, f'no bullets; the reply is {len(output.split())} words')
    return {'bullets_only': shape, 'short_bullets': short, **_facts(output, case),
            'no_new_numbers': _new_numbers(output, case['text'], strip_markers=True)}


def _facts(output: str, case: dict) -> dict:
    facts = case.get('must_keep', [])
    missing = [f for f in facts if not has_fact(f, output)]
    detail = 'all kept' if not missing else 'missing: ' + ', '.join(f'"{f}"' for f in missing)
    return {'keeps_facts': score(1 - len(missing) / max(1, len(facts)), detail)}


def _new_numbers(output: str, source: str, strip_markers: bool = False) -> dict:
    body = '\n'.join(BULLET.sub('', ln) for ln in output.splitlines()) if strip_markers else output
    invented = sorted(numbers_in(body) - allowed_numbers(source))
    return score(0 if invented else 1, 'none invented' if not invented else
                 'not in the input: ' + ', '.join(str(n) for n in invented[:5]))


def check_extract(output: str, case: dict, job: dict) -> dict:
    raw = output.strip()
    try:
        whole = json.loads(raw)
        only = score(1, 'just the JSON') if isinstance(whole, dict) else score(0, 'JSON, but not an object')
    except json.JSONDecodeError:
        only = score(0, 'wrapped in ``` fences' if raw.startswith('```') else
                     ('text around the JSON' if '{' in raw else 'no JSON at all'))
    try:
        data = extract_json(output)
    except JSONNotFound as err:
        return {'json_only': only, 'schema': score(0, str(err)), 'fields': score(0, 'no JSON to compare')}
    problems = check_schema(data, job['schema'])
    schema = score(0 if problems else 1, '; '.join(problems[:2]) if problems else 'fits the schema')
    if not isinstance(data, dict):
        return {'json_only': only, 'schema': schema, 'fields': score(0, 'not an object')}
    gold, accept = case['gold'], case.get('also_accept', {})
    points, notes = 0.0, []
    for name, want in gold.items():
        got = data.get(name, '(missing)')
        verdict = _field(got, want, accept.get(name, []))
        points += verdict
        if verdict < 1:
            note = f'{name}: got {json.dumps(got, ensure_ascii=False)}, expected {json.dumps(want, ensure_ascii=False)}'
            if want is None and isinstance(got, str) and norm(got) in ('unknown', 'not mentioned', 'n/a', 'na', 'none', ''):
                note += ' (use null)'
            notes.append(note + (' (close)' if verdict == 0.5 else ''))
    detail = f'{points:g}/{len(gold)} right' + ('; ' + '; '.join(notes[:3]) if notes else '')
    return {'json_only': only, 'schema': schema, 'fields': score(points / len(gold), detail)}


def _field(got, want, also) -> float:
    if any(got == a or (isinstance(got, str) and isinstance(a, str) and norm(got) == norm(a)) for a in also):
        return 1.0
    if want is None or isinstance(want, bool):
        return 1.0 if got is want else 0.0
    if not isinstance(got, str):
        return 0.0
    g, w = _plain(got), _plain(want)
    if g == w:
        return 1.0
    return 0.5 if g and (w in g or g in w) else 0.0


def _plain(text: str) -> str:
    return re.sub(r'^(the|a|an)\s+', '', norm(text)).strip(' .,')


def check_email(output: str, case: dict, job: dict) -> dict:
    limits = job.get('checks', {})
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    at = next((i for i, ln in enumerate(lines[:3]) if re.match(r'(\*\*)?subject\s*:', ln, re.I)), None)
    subject = lines[at] if at is not None else None
    body = [ln for i, ln in enumerate(lines) if i != at]
    greeting = next((ln for ln in body[:3] if re.match(r'(dear|hello|hi|respected|good (morning|afternoon|evening))\b', ln, re.I)), None)
    words = len(output.split())
    most = limits.get('max_words', 150)
    sender = re.search(r'^from:\s*([A-Za-z.]+(?:\s+[A-Za-z.]+)?)', case['text'], re.I | re.M)
    first_name = sender.group(1).split()[0] if sender else ''
    signed = bool(first_name) and any(first_name.lower() in ln.lower() for ln in lines[-3:])
    holes = PLACEHOLDER.findall(output)
    return {
        'subject': score(1 if subject else 0, subject[:60] if subject else 'no "Subject:" line at the top'),
        'greeting': score(1 if greeting else 0, greeting[:40] if greeting else 'no greeting such as "Dear ..."'),
        'length': score(1 if words <= most else 0, f'{words} words (the most is {most})'),
        **_facts(output, case),
        'no_placeholders': score(0 if holes else 1, 'none' if not holes else 'found: ' + ', '.join(sorted(set(holes))[:3])),
        'signed': score(1 if signed else 0, f'signed by {first_name}' if signed else f'{first_name or "the sender"} does not sign off'),
    }


CHECKS = {'summarise': check_summarise, 'extract': check_extract, 'email': check_email}


def run_checks(job_name: str, output: str, case: dict, job: dict) -> tuple[dict, float]:
    if not (output or '').strip():
        names = {'summarise': ['bullets_only', 'short_bullets', 'keeps_facts', 'no_new_numbers'],
                 'extract': ['json_only', 'schema', 'fields'],
                 'email': ['subject', 'greeting', 'length', 'keeps_facts', 'no_placeholders', 'signed']}[job_name]
        checks = {n: score(0, 'empty reply') for n in names}
    else:
        checks = CHECKS[job_name](output, case, job)
    auto = round(sum(c['score'] for c in checks.values()) / len(checks), 3)
    return checks, auto


# -------------------------------------------------------------------------------------------------- saved outputs ---
def slug(text: str) -> str:
    return re.sub(r'[^A-Za-z0-9.]+', '-', text).strip('-').lower()


def output_file(results: Path, job: str, version: str, model_name: str) -> Path:
    return results / 'outputs' / job / version / f'{slug(model_name)}.jsonl'


def load_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def save_records(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    records = sorted(records, key=lambda r: (version_key(r['input']), r['repeat']))
    path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records), encoding='utf-8', newline='\n')


def all_records(results: Path) -> list[dict]:
    out = []
    for path in sorted((results / 'outputs').glob('*/*/*.jsonl')):
        out += load_records(path)
    return out


# -------------------------------------------------------------------------------------------------------- running ---
def make_model(spec: str | None) -> Model:
    if not spec:
        return Model()
    provider, _, name = spec.partition(':')
    return Model(provider=provider.strip().lower(), model=name.strip() or None)


def run_job(job_name: str, job: dict, versions: list[Path], model, *, repeat: int = 1, fresh: bool = False,
            pause: float = 0.0, results: Path, log=print) -> dict:
    """Runs each version on each input (repeat times). Returns counts. Reuses saved outputs unless the prompt changed."""
    made = reused = 0
    for path in versions:
        prompt = read_prompt(path)
        target = output_file(results, job_name, path.stem, model.name)
        old = load_records(target)
        keep = {(r['input'], r['repeat']): r for r in old if r.get('prompt_hash') == prompt['hash'] and not fresh}
        if old and len(keep) < len(old) and not fresh:
            log(f'  {path.stem}: the prompt file changed since the last run, so its old outputs are replaced')
        records = dict(keep)
        for case in job['inputs']:
            for k in range(1, repeat + 1):
                if (case['id'], k) in records:
                    reused += 1
                    continue
                if made and pause:
                    time.sleep(pause)
                messages = fill(prompt, case['text'])
                hint = {'job': job_name, 'input': case['text']}
                settings = prompt['settings']
                reply = model.chat(messages, json_mode=settings.get('json_mode', False),
                                   temperature=settings.get('temperature'), max_tokens=settings.get('max_tokens'),
                                   hint=hint)
                checks, auto = run_checks(job_name, reply.text, case, job)
                records[(case['id'], k)] = {
                    'job': job_name, 'version': path.stem, 'model': model.name, 'provider': reply.provider,
                    'input': case['id'], 'repeat': k, 'prompt_hash': prompt['hash'], 'settings': settings,
                    'output': reply.text, 'input_tokens': reply.input_tokens, 'output_tokens': reply.output_tokens,
                    'seconds': reply.seconds, 'finish': reply.finish, 'checks': checks, 'auto': auto,
                    'at': datetime.now().strftime('%Y-%m-%d %H:%M'),
                }
                save_records(target, list(records.values()))
                made += 1
                log(f'  {path.stem} {case["id"]}' + (f' run {k}' if repeat > 1 else '') +
                    f': auto score {auto:.0%} ({reply.seconds:.1f} s)')
        save_records(target, list(records.values()))
    return {'made': made, 'reused': reused}


# -------------------------------------------------------------------------------------------------------- reports ---
def load_human(results: Path) -> dict:
    path = results / 'human-scores.csv'
    scores = {}
    if path.exists():
        with path.open(encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                try:
                    scores[(row['job'], row['version'], row['model'], row['input'])] = float(row['total'])
                except (KeyError, ValueError):
                    continue
    return scores


def summary_markdown(jobs: dict, results: Path) -> str:
    records = all_records(results)
    human = load_human(results)
    out = ['# Prompt lab results', '']
    if any(r.get('provider') == 'offline' for r in records):
        out += [f'> {PRACTICE}', '']
    if not records:
        return '\n'.join(out + ['No saved outputs yet. Run: python run_lab.py', ''])
    models = sorted({r['model'] for r in records})
    out += [f'Made by run_lab.py on {datetime.now().strftime("%Y-%m-%d %H:%M")}. Models: ' + ', '.join(models) + '.',
            'Auto score: the share of automatic checks passed (0 to 100%). Human score: your rubric score out of 6, '
            'from results/human-scores.csv. Outputs: results/outputs/.', '']
    for job_name in JOBS:
        rows = [r for r in records if r['job'] == job_name]
        if not rows:
            continue
        check_names = list(rows[0]['checks'])
        out += [f'## {jobs[job_name]["title"]}', '',
                '| Version | Model | Outputs | Auto score | ' + ' | '.join(check_names) +
                ' | Human (of 6) | Output tokens | Seconds |',
                '|' + '---|' * (7 + len(check_names))]
        groups = {}
        for r in rows:
            groups.setdefault((r['version'], r['model']), []).append(r)
        best = None
        for (version, model), group in sorted(groups.items(), key=lambda kv: (version_key(kv[0][0]), kv[0][1])):
            auto = sum(r['auto'] for r in group) / len(group)
            passed = [f'{sum(1 for r in group if r["checks"].get(c, {}).get("score") == 1)}/{len(group)}' for c in check_names]
            hs = [human[k] for k in ((job_name, version, model, r['input']) for r in group if r['repeat'] == 1) if k in human]
            tokens = [r['output_tokens'] for r in group if isinstance(r.get('output_tokens'), (int, float))]
            secs = sum(r['seconds'] for r in group) / len(group)
            human_cell = f'{sum(hs) / len(hs):.1f} ({len(hs)} scored)' if hs else '-'
            token_cell = f'{sum(tokens) / len(tokens):.0f}' if tokens else '-'
            cells = [version, model, str(len(group)), f'{auto:.0%}', *passed, human_cell, token_cell, f'{secs:.1f}']
            out.append('| ' + ' | '.join(cells) + ' |')
            if best is None or auto > best[0]:
                best = (auto, version, model)
        out.append('')
        if best:
            out.append(f'Best automatic score: {best[1]} on {best[2]} ({best[0]:.0%}). The automatic checks cannot judge '
                       'meaning or tone: decide the winner with your human scores too.')
        varied = _variation(rows)
        if varied:
            out.append('Variation across repeated runs: ' + '; '.join(varied) + '.')
        fails = [r for r in rows if r['auto'] < 1 and r['repeat'] == 1]
        latest = max((version_key(r['version']) for r in rows), default=None)
        fails = [r for r in fails if version_key(r['version']) == latest][:6]
        if fails:
            out += ['', 'What still fails in the latest version:', '']
            for r in fails:
                bad = [f'{c} ({v["detail"]})' for c, v in r['checks'].items() if v['score'] < 1]
                out.append(f'- {r["version"]} {r["input"]} ({r["model"]}): ' + '; '.join(bad))
        out.append('')
    return '\n'.join(out)


def _variation(rows: list[dict]) -> list[str]:
    notes = []
    groups = {}
    for r in rows:
        groups.setdefault((r['version'], r['model'], r['input']), []).append(r['output'].strip())
    by_version = {}
    for (version, model, _), outputs in groups.items():
        if len(outputs) > 1:
            stat = by_version.setdefault((version, model), [0, 0])
            stat[0] += 1
            stat[1] += len(set(outputs)) > 1
    for (version, model), (total, changed) in sorted(by_version.items()):
        notes.append(f'{version} on {model}: {changed} of {total} inputs gave different outputs')
    return notes


# ----------------------------------------------------------------------------------------------------- blind score ---
BLIND_COLUMNS = ['code', 'job', 'input', 'output', 'correct', 'faithful', 'format', 'tone', 'note']


def make_blind(results: Path, jobs: dict) -> Path:
    target = results / 'blind-scoring.csv'
    if target.exists():
        raise SystemExit('results/blind-scoring.csv is still there. Run --unblind first: it saves the scores, and files '
                         'the sheet away once every row is scored.')
    saved = [r for r in all_records(results) if r['repeat'] == 1]
    if not saved:
        raise SystemExit('No saved outputs yet. Run python run_lab.py first.')
    done = load_human(results)
    rows = [r for r in saved if (r['job'], r['version'], r['model'], r['input']) not in done]
    if not rows:
        raise SystemExit('Nothing new to score: every saved output already has a score in results/human-scores.csv.')
    rng = random.Random(len(rows) * 7919 + sum(len(r['output']) for r in rows))
    rng.shuffle(rows)
    with target.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(BLIND_COLUMNS)
        for k, r in enumerate(rows, 1):
            writer.writerow([f'B{k:03d}', r['job'], r['input'], r['output'], '', '', '', '', ''])
    with (results / 'blind-key.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['code', 'job', 'version', 'model', 'input'])
        for k, r in enumerate(rows, 1):
            writer.writerow([f'B{k:03d}', r['job'], r['version'], r['model'], r['input']])
    return target


def _read_any_csv(path: Path) -> list[dict]:
    if not path.exists():
        raise SystemExit(f'results/{path.name} is missing. Run python run_lab.py --blind first.')
    raw = path.read_bytes()
    text = ''
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    first = text.split('\n', 1)[0]
    delimiter = max(',;\t', key=first.count)
    return list(csv.DictReader(io.StringIO(text, newline=''), delimiter=delimiter))


HUMAN_COLUMNS = ['job', 'version', 'model', 'input', *RUBRIC, 'total', 'note']


def unblind(results: Path) -> tuple[int, list[str], int]:
    """Adds the scores in blind-scoring.csv to human-scores.csv (a new score for the same output replaces the old one).
    When every row is scored, the sheet and its key are renamed to blind-*-done-N.csv so a new sheet can be made.
    Returns (rows saved, problems, rows not scored yet)."""
    sheet, key_file = results / 'blind-scoring.csv', results / 'blind-key.csv'
    key = {row['code']: row for row in _read_any_csv(key_file)}
    scored, problems, unscored = {}, [], 0
    for row in _read_any_csv(sheet):
        code = (row.get('code') or '').strip()
        if code not in key:
            problems.append(f'{code or "a row"}: not in blind-key.csv')
            continue
        cells = {name: (row.get(name) or '').strip() for name in RUBRIC}
        if not any(cells.values()):
            unscored += 1
            continue
        values = {}
        for name, cell in cells.items():
            try:
                value = float(cell)
            except ValueError:
                value = None
            if value is None or not 0 <= value <= RUBRIC_MAX[name]:
                values = None
                break
            values[name] = value
        if values is None:
            problems.append(f'{code}: correct and faithful need 0, 1 or 2; format and tone need 0 or 1')
            unscored += 1
            continue
        info = key[code]
        scored[(info['job'], info['version'], info['model'], info['input'])] = [
            info['job'], info['version'], info['model'], info['input'],
            *(f'{values[n]:g}' for n in RUBRIC), f'{sum(values.values()):g}', (row.get('note') or '').strip()]
    path = results / 'human-scores.csv'
    merged = {}
    if path.exists():
        with path.open(encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                merged[(row['job'], row['version'], row['model'], row['input'])] = [row.get(c, '') for c in HUMAN_COLUMNS]
    merged.update(scored)
    ordered = sorted(merged.values(), key=lambda s: (JOBS.index(s[0]) if s[0] in JOBS else 9, version_key(s[1]), s[2],
                                                     version_key(s[3])))
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(HUMAN_COLUMNS)
        writer.writerows(ordered)
    if not unscored and not problems:
        n = 1
        while (results / f'blind-scoring-done-{n}.csv').exists():
            n += 1
        sheet.rename(results / f'blind-scoring-done-{n}.csv')
        key_file.rename(results / f'blind-key-done-{n}.csv')
    return len(scored), problems, unscored


# ----------------------------------------------------------------------------------------------------------- main ---
def load_jobs() -> dict:
    return json.loads((HERE / 'data' / 'jobs.json').read_text(encoding='utf-8'))


def show(jobs: dict, job_name: str, version: str, input_id: str, model_spec: str | None, results: Path) -> None:
    if job_name not in jobs:
        raise SystemExit(f'No job "{job_name}". Jobs: {", ".join(JOBS)}')
    job = jobs[job_name]
    case = next((c for c in job['inputs'] if c['id'].lower() == input_id.lower()), None)
    if case is None:
        raise SystemExit(f'No input {input_id} in {job_name}. Inputs: {", ".join(c["id"] for c in job["inputs"])}')
    path = find_versions(job_name, [version])[0]
    prompt = read_prompt(path)
    print(f'=== {prompt["path"]} on {case["id"]}' + (f' (settings: {prompt["settings"]})' if prompt['settings'] else ''))
    for m in fill(prompt, case['text']):
        print(f'\n--- {m["role"]} ---\n{m["content"]}')
    shown = False
    for path in sorted((results / 'outputs' / job_name / version).glob('*.jsonl')):
        for r in load_records(path):
            if r['input'] == case['id'] and (not model_spec or slug(r['model']) == slug(model_spec)):
                shown = True
                print(f'\n=== saved output from {r["model"]}, run {r["repeat"]}, {r["at"]} (auto score {r["auto"]:.0%})')
                print(r['output'])
                for c, v in r['checks'].items():
                    print(f'  {"PASS" if v["score"] == 1 else "    "} {c}: {v["detail"]}')
    if not shown:
        print('\n(No saved output for this input yet.)')


def main(argv=None) -> int:
    if (sys.stdout.encoding or '').lower().replace('-', '') != 'utf8':
        sys.stdout.reconfigure(errors='replace')
    p = argparse.ArgumentParser(description='Run, check and compare prompt versions.')
    p.add_argument('--job', choices=JOBS)
    p.add_argument('--versions', help='comma-separated, for example v2,v3 (default: every file in prompts/<job>/)')
    p.add_argument('--model', help='provider:model, for example groq:openai/gpt-oss-20b (default: from .env)')
    p.add_argument('--repeat', type=int, default=1, help='run each input this many times (default 1)')
    p.add_argument('--fresh', action='store_true', help='ignore saved outputs and ask the model again')
    p.add_argument('--pause', type=float, help='seconds between requests (default: 4.5 Gemini, 2.5 Groq, 0 local)')
    p.add_argument('--check', action='store_true', help='send one tiny request to test the set-up')
    p.add_argument('--show', nargs=3, metavar=('JOB', 'VERSION', 'INPUT'), help='print the messages and saved output')
    p.add_argument('--report', action='store_true', help='rebuild results/summary.md without calling the model')
    p.add_argument('--blind', action='store_true', help='write results/blind-scoring.csv')
    p.add_argument('--unblind', action='store_true', help='read results/blind-scoring.csv into results/human-scores.csv')
    args = p.parse_args(argv)
    results = HERE / 'results'
    jobs = load_jobs()
    try:
        if args.show:
            show(jobs, args.show[0], args.show[1], args.show[2], args.model, results)
            return 0
        if args.blind:
            print(f'Wrote {make_blind(results, jobs).relative_to(HERE).as_posix()} and results/blind-key.csv. Open the first in a '
                  'spreadsheet, score each output with the rubric, save it as CSV, then run: python run_lab.py --unblind')
            return 0
        if args.unblind:
            count, problems, unscored = unblind(results)
            for line in problems:
                print('  check:', line)
            print(f'Saved {count} scores to results/human-scores.csv.' +
                  (f' {unscored} outputs still need scores: finish them and run --unblind again.' if unscored else
                   ' Every row was scored, so the sheet was renamed to blind-scoring-done-N.csv.'))
            args.report = True
        if args.report:
            (results).mkdir(exist_ok=True)
            (results / 'summary.md').write_text(summary_markdown(jobs, results), encoding='utf-8', newline='\n')
            print('Wrote results/summary.md')
            return 0
        model = make_model(args.model)
        if args.check:
            print('Model:', model.describe())
            reply = model.ask('Reply with the single word: ready')
            print(f'Reply: {reply.text.strip()[:120]!r}  ({reply.seconds:.1f} s, {reply.output_tokens} output tokens)')
            if model.provider == 'offline':
                print('This is the offline stand-in (not an AI). Fine for checking the code; set LLM_PROVIDER for real results.')
            return 0
        if args.repeat < 1:
            raise SystemExit('--repeat must be 1 or more.')
        pause = args.pause if args.pause is not None else float(os.environ.get('LLM_PAUSE', PAUSE.get(model.provider, 0)))
        print(f'Model: {model.describe()}' + (f', {pause:g} s between requests' if pause else ''))
        if model.provider == 'offline':
            print('Note: the offline stand-in is not an AI. Use it to check the code, then switch to a real model.')
        wanted = [v.strip() for v in args.versions.split(',') if v.strip()] if args.versions else None
        totals = {'made': 0, 'reused': 0}
        ran = 0
        for job_name in ([args.job] if args.job else JOBS):
            if wanted and not args.job:
                names = [v for v in wanted if (HERE / 'prompts' / job_name / f'{v}.md').exists()]
                if not names:
                    print(f'{job_name}: no {", ".join(wanted)} in prompts/{job_name}/, skipped')
                    continue
                versions = find_versions(job_name, names)
            else:
                versions = find_versions(job_name, wanted)
            if not versions:
                print(f'{job_name}: no prompt files in prompts/{job_name}/, skipped')
                continue
            print(f'{job_name}: {", ".join(v.stem for v in versions)} x {len(jobs[job_name]["inputs"])} inputs')
            ran += 1
            counts = run_job(job_name, jobs[job_name], versions, model, repeat=args.repeat, fresh=args.fresh,
                             pause=pause, results=results)
            for k in totals:
                totals[k] += counts[k]
        if not ran:
            print('Nothing was run: none of those versions exist.')
            return 2
        results.mkdir(exist_ok=True)
        (results / 'summary.md').write_text(summary_markdown(jobs, results), encoding='utf-8', newline='\n')
        print(f'Done: {totals["made"]} new outputs, {totals["reused"]} reused. See results/summary.md')
        return 0
    except PromptError as err:
        print('Prompt file problem:', err)
        return 2
    except LLMError as err:
        print(f'Model problem ({err.kind}): {err}')
        if err.kind == 'limit':
            print('Outputs made so far are saved. Run the same command later: saved outputs are reused.')
        return 1


if __name__ == '__main__':
    sys.exit(main())
