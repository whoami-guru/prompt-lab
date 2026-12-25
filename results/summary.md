# Prompt lab results

Made by run_lab.py on 2026-12-25 18:18. Models: gemini:gemini-3.5-flash-lite.
Auto score: the share of automatic checks passed (0 to 100%). Human score: your rubric score out of 6, from results/human-scores.csv. Outputs: results/outputs/.

## Summarise a campus notice

| Version | Model | Outputs | Auto score | bullets_only | short_bullets | keeps_facts | no_new_numbers | Human (of 6) | Output tokens | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|
| v1 | gemini:gemini-3.5-flash-lite | 5 | 64% | 0/5 | 2/5 | 4/5 | 5/5 | 5.2 (5 scored) | 128 | 3.4 |
| v2 | gemini:gemini-3.5-flash-lite | 5 | 92% | 5/5 | 2/5 | 3/5 | 5/5 | 5.6 (5 scored) | 79 | 3.9 |
| v3 | gemini:gemini-3.5-flash-lite | 5 | 95% | 5/5 | 3/5 | 4/5 | 5/5 | 5.0 (5 scored) | 81 | 7.6 |

Best automatic score: v3 on gemini:gemini-3.5-flash-lite (95%). The automatic checks cannot judge meaning or tone: decide the winner with your human scores too.

What still fails in the latest version:

- v3 S2 (gemini:gemini-3.5-flash-lite): short_bullets (longest bullet 22 words; 1 over 20)
- v3 S4 (gemini:gemini-3.5-flash-lite): short_bullets (longest bullet 23 words; 1 over 20); keeps_facts (missing: "75%")

## Turn a messy lost-and-found message into JSON

| Version | Model | Outputs | Auto score | json_only | schema | fields | Human (of 6) | Output tokens | Seconds |
|---|---|---|---|---|---|---|---|---|---|
| v1 | gemini:gemini-3.5-flash-lite | 5 | 0% | 0/5 | 0/5 | 0/5 | 6.0 (5 scored) | 95 | 1.4 |
| v2 | gemini:gemini-3.5-flash-lite | 5 | 61% | 0/5 | 5/5 | 0/5 | 5.2 (5 scored) | 96 | 1.9 |
| v3 | gemini:gemini-3.5-flash-lite | 5 | 96% | 5/5 | 5/5 | 0/5 | 5.2 (5 scored) | 81 | 2.1 |

Best automatic score: v3 on gemini:gemini-3.5-flash-lite (96%). The automatic checks cannot judge meaning or tone: decide the winner with your human scores too.

What still fails in the latest version:

- v3 E1 (gemini:gemini-3.5-flash-lite): fields (5.5/7 right; item: got "black bottle", expected "water bottle"; contact_room: got "K-214, kaveri hostel", expected "K-214" (close))
- v3 E2 (gemini:gemini-3.5-flash-lite): fields (6.5/7 right; item: got "casio calculator (fx-991)", expected "calculator" (close))
- v3 E3 (gemini:gemini-3.5-flash-lite): fields (6.5/7 right; item: got "Grey hoodie with the robotics club logo", expected "hoodie" (close))
- v3 E4 (gemini:gemini-3.5-flash-lite): fields (5.5/7 right; item: got "set of keys", expected "keys" (close); contact_room: got "Help Desk", expected null)
- v3 E5 (gemini:gemini-3.5-flash-lite): fields (6.5/7 right; item: got "silver earring", expected "earring" (close))

## Write a polite email

| Version | Model | Outputs | Auto score | subject | greeting | length | keeps_facts | no_placeholders | signed | Human (of 6) | Output tokens | Seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v1 | gemini:gemini-3.5-flash-lite | 5 | 82% | 5/5 | 5/5 | 4/5 | 4/5 | 2/5 | 4/5 | 5.2 (5 scored) | 171 | 2.5 |
| v2 | gemini:gemini-3.5-flash-lite | 5 | 99% | 5/5 | 5/5 | 5/5 | 4/5 | 5/5 | 5/5 | 5.6 (5 scored) | 157 | 4.6 |
| v3 | gemini:gemini-3.5-flash-lite | 5 | 100% | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 5/5 | 5.2 (5 scored) | 110 | 2.3 |

Best automatic score: v3 on gemini:gemini-3.5-flash-lite (100%). The automatic checks cannot judge meaning or tone: decide the winner with your human scores too.
