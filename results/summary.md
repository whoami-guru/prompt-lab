# Prompt lab results

Made by run_lab.py on 2026-12-25 17:50. Models: gemini:gemini-3.5-flash-lite.
Auto score: the share of automatic checks passed (0 to 100%). Human score: your rubric score out of 6, from results/human-scores.csv. Outputs: results/outputs/.

## Summarise a campus notice

| Version | Model | Outputs | Auto score | bullets_only | short_bullets | keeps_facts | no_new_numbers | Human (of 6) | Output tokens | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| v1 | gemini:gemini-3.5-flash-lite | 5 | 64% | 0/5 | 2/5 | 4/5 | 5/5 | - | 128 | 3.4 |
| v2 | gemini:gemini-3.5-flash-lite | 5 | 92% | 5/5 | 2/5 | 3/5 | 5/5 | - | 79 | 3.9 |
| v3 | gemini:gemini-3.5-flash-lite | 5 | 95% | 5/5 | 3/5 | 4/5 | 5/5 | - | 81 | 7.6 |

Best automatic score: v3 on gemini:gemini-3.5-flash-lite (95%). The automatic checks cannot judge meaning or tone: decide the winner with your human scores too.

What still fails in the latest version:

- v3 S2 (gemini:gemini-3.5-flash-lite): short_bullets (longest bullet 22 words; 1 over 20)
- v3 S4 (gemini:gemini-3.5-flash-lite): short_bullets (longest bullet 23 words; 1 over 20); keeps_facts (missing: "75%")
