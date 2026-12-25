# Prompt engineering lab

_Replace every line in italics. Keep the headings._

Three jobs (summarise a notice, extract JSON from a message, write a polite email), each tested with several prompt
versions on five fixed inputs, scored automatically and by hand, and compared across two models.

## How to run it

```
python -m unittest discover -s tests          # the tests (no key needed)
copy .env.example .env                         # Windows; on macOS or Linux: cp .env.example .env
python -m aikit                                # choose a model in .env first; this checks the set-up
python run_lab.py                              # runs every prompt version on every input
python run_lab.py --report                     # rebuilds results/summary.md from the saved outputs
```

_Python version you used, and which model(s) with which settings._

## Results

_Paste each job's table from results/summary.md here, with one line per version saying what changed. Then say which
version won for each job, by how much, and why. Use the human scores, not only the automatic score._

### Summarise

_Table and winner._

### Extract

_Table and winner._

### Email

_Table and winner._

## What changed in each version, and why

_For each job: v1 to v2 to v3 (and more), one or two lines each. The reason should point to failures in the previous
version (a check, an input, a quote from an output)._

## Second model

_Which model, the winning prompts' results on it, and what transferred badly. Which model would you choose for each
job, and why?_

## Decisions and disagreements

_Rules you chose for unclear cases (for example, whether a treat counts as a reward), and any expected answer in
data/jobs.json you think is wrong, with your reason._

## Limits

_What these tests cannot tell you: five inputs per job, one or two models, scored by one person._

## Files

- `prompts/<job>/vN.md`: every version, with notes on what changed
- `data/jobs.json`: the jobs, the five inputs each, and the expected answers
- `results/outputs/`: every output, with its automatic checks
- `results/summary.md`: the tables
- `results/human-scores.csv`: the rubric scores
- `docs/prompt-lab-record.xlsx`: the workbook
