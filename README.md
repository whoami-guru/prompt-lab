# Prompt Engineering Lab

A Python-based experiment in designing, testing and comparing prompts for three tasks: summarising campus notices, extracting lost-and-found details into JSON, and writing polite emails. Each task uses five fixed inputs and three prompt versions. The lab records model responses, automatic checks and rubric scores.

## How to run it

From the project root (Windows PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests
Copy-Item .env.example .env
```

Edit `.env` locally to select a provider and model and add your own API keys. Never commit `.env`. Example configuration (replace placeholders locally):

```dotenv
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=YOUR_GEMINI_KEY
GROQ_API_KEY=YOUR_GROQ_KEY
```

Use model IDs available to your accounts. The offline provider can be used for practice without real model calls; it is not a substitute for the real-model experiment.

```powershell
python -m aikit
python run_lab.py
python run_lab.py --job summarise --versions v2 --model groq:openai/gpt-oss-20b
python run_lab.py --job extract --versions v3 --model groq:openai/gpt-oss-20b
python run_lab.py --job email --versions v2 --model groq:openai/gpt-oss-20b
python run_lab.py --report
```

The runner saves outputs and checks under `results/`. For manual evaluation, use `python run_lab.py --blind`, score the generated CSV, then run `python run_lab.py --unblind` and `python run_lab.py --report`. Back up existing scores before regenerating blind sheets. The full experiment produced 45 Gemini outputs and 15 Groq outputs.

## Results

The following figures are from the report generated on 25 December 2026. Automatic scores are percentages of checks passed; human scores are averages out of six. A dash means no score was available in that report, not zero. See `results/summary.md` for individual checks.

### Summarise

| Model | Version | Outputs | Auto | Human |
|---|---|---:|---:|---:|
| Gemini | V1 | 5 | 64% | 5.2 |
| Gemini | V2 | 5 | 92% | 5.6 |
| Gemini | V3 | 5 | 95% | 5.0 |
| Groq | V2 | 5 | 97% | 5.0 |

Select V2 for the primary-model prompt: it leads Gemini human scores by 0.4 over V1 and 0.6 over V3, while improving automatic checks over V1. On V2, Groq leads Gemini by 5 percentage points automatically, but both preserved all required facts in only 3/5 cases. Groq's human score must be reviewed before a final model choice.

### Extract

| Model | Version | Outputs | Auto | Human |
|---|---|---:|---:|---:|
| Gemini | V1 | 5 | 0% | 6.0 |
| Gemini | V2 | 5 | 61% | 5.2 |
| Gemini | V3 | 5 | 96% | 5.2 |
| Groq | V3 | 5 | 94% | 6.0 |

Select V3 for structured output: both models returned JSON-only responses matching the schema in all five cases. Gemini leads Groq by 2 percentage points on automatic checks. Field values still differed from expected answers, often because item descriptions included extra words. The V1 human score of 6.0 conflicts with the failed JSON checks; review those scores against the format rubric before treating them as final. Gemini is the provisional model choice for extraction based on automatic results.

### Email

| Model | Version | Outputs | Auto | Human |
|---|---|---:|---:|---:|
| Gemini | V1 | 5 | 82% | 5.2 |
| Gemini | V2 | 5 | 99% | 5.6 |
| Gemini | V3 | 5 | 100% | 5.2 |
| Groq | V2 | 5 | 94% | 5.8 |

Select V2 based on the highest recorded Gemini human score, 0.4 above V1 and V3. Gemini V2 leads Groq V2 by 5 percentage points automatically; Groq passed the facts check on 2/5 cases versus Gemini's 4/5. Gemini is the provisional choice for email. V3 is an alternative when automatic checks are the priority.

## What changed in each version, and why

- **Summarise:** V1 gave minimal instructions and passed bullets-only on 0/5 cases. V2 specified bullet count, length and facts, passing bullets-only on 5/5. V3 prioritised actionable facts and prohibited invention; short bullets improved from 2/5 to 3/5 on Gemini, but some bullets remained too long and S4 omitted 75%.
- **Extract:** V1 did not specify a schema and failed JSON-only checks on all cases. V2 specified keys, types and date/time formats; schema passed 5/5 but JSON-only passed 0/5. V3 explicitly required JSON without Markdown and clarified ambiguous dates, time ranges and rewards; JSON-only passed 5/5. Item names and contact rooms still need refinement.
- **Email:** V1 left structure and tone open; no-placeholders passed 2/5. V2 specified structure, length and no placeholders, passing no-placeholders 5/5. V3 stressed using only supplied facts and avoiding excessive apologies; Gemini reached 100% automatically, though its recorded human score was lower than V2.

## Second model

Gemini (`gemini-3.5-flash-lite`) was compared with Groq (`openai/gpt-oss-20b`) on the same selected versions and five inputs per task.

| Task | Version | Gemini auto | Groq auto | Difference (Groq minus Gemini) |
|---|---|---:|---:|---:|
| Summarise | V2 | 92% | 97% | +5 pp |
| Extract | V3 | 96% | 94% | -2 pp |
| Email | V2 | 99% | 94% | -5 pp |

Groq is a promising summarisation option because all five outputs passed the short-bullet check, but both models missed facts. Gemini is provisionally preferred for extraction and email on automatic scores. The report shown here did not yet include Groq human scores; compare those before finalising model choices. These results do not establish a universal winner.

## Decisions and disagreements

- Use 2026 for dates without a year, as specified in the extraction prompts. A weekday alone is not enough to infer a calendar date.
- Use the start of a stated time range. A promised treat or chocolates counts as a reward; otherwise do not infer one.
- Keep unknown fields null (except required item and boolean fields). A help desk is not a room number.
- The field checker can penalise a descriptive item name such as `silver earring` when the expected value is `earring`. This may be a semantic near-match, but the expected canonical value is still different. Consider separating item type from description in a future schema.
- Automatic format checks and human judgement measure different things. Recheck the unusually high V1 extraction human score and apply the same format rubric across versions.

## Limits

Only five inputs per task and one run per model/version combination were used. The second model was tested only on selected versions, so this is not a full cross-model comparison. Automatic checks may miss semantic errors; manual scores may be subjective. Repeat runs, more inputs and independent reviewers would improve confidence. Human scores and model choices should be updated after the final scoring import.

## Files

- `prompts/<job>/vN.md`: prompt versions and change notes.
- `data/jobs.json`: fixed inputs and expected answers.
- `run_lab.py`: runner, checks, reporting and scoring workflow.
- `aikit/`: provider and utility code.
- `tests/`: automated tests.
- `results/outputs/`: saved responses and checks.
- `results/summary.md`: generated report.
- `results/human-scores.csv`: manual rubric scores.
- `docs/prompt-lab-record.xlsx`: evaluation workbook.
- `.env.example`: configuration template without secrets.

## Security

Keep `.env` and `.venv/` out of Git. Revoke any keys exposed in screenshots or commits and replace them locally. Review saved outputs and staged files for secrets before publishing.
