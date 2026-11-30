# Evaluation: Qwen3.5-4B-Q4_K_M

Model `Qwen3.5-4B-Q4_K_M` · run 2026-11-30T12:04:21+00:00 · 34 questions

| Metric | Result |
|---|---|
| Overall pass rate | 25/34 (74%) |
| Correct behaviour (answer / refuse / abstain) | 31/34 (91%) |
| Numeric accuracy vs XBRL (all numbers correct) | 11/17 (65%) |
| Cites the expected companies | 24/24 (100%) |
| Valid citations (no invented ids, at least one) | 24/24 (100%) |
| Numbers found in cited sources (grounding) | 82/88 (93%) |
| Qualitative keywords present | 7/7 (100%) |
| Mentions periods in cross-year comparisons | 3/3 (100%) |
| Time to first token, median / p90 (s) | 33.2 / 54.3 |
| Generation speed, mean (tokens/s) | 12.9 |
| Prompt size, mean (tokens) | 1639 |

## By category

| Category | Passed |
|---|---|
| numeric | 10/15 (67%) |
| comparison | 1/4 (25%) |
| qualitative | 7/7 (100%) |
| trick | 0/1 (0%) |
| refusal | 5/5 (100%) |
| abstain | 2/2 (100%) |

## Per question

| Id | Pass | Expected | Got | Failed checks | TTFT (s) |
|---|---|---|---|---|---|
| N01 | yes | answer | answer | - | 47.87 |
| N02 | no | answer | answer | numeric | 40.95 |
| N03 | yes | answer | answer | - | 2.24 |
| N04 | no | answer | answer | numeric | 2.22 |
| N05 | no | answer | answer | numeric | 2.22 |
| N06 | yes | answer | answer | - | 33.22 |
| N07 | no | answer | abstain | behaviour | 37.04 |
| N08 | yes | answer | answer | - | 2.3 |
| N09 | yes | answer | answer | - | 2.33 |
| N10 | yes | answer | answer | - | 2.25 |
| N11 | no | answer | answer | numeric | 2.28 |
| N12 | yes | answer | answer | - | 59.65 |
| N13 | yes | answer | answer | - | 50.13 |
| N14 | yes | answer | answer | - | 47.97 |
| N15 | yes | answer | answer | - | 40.46 |
| C01 | no | answer | answer | numeric | 58.48 |
| C02 | no | answer | answer | numeric | 33.99 |
| C03 | no | answer | abstain | behaviour | 54.29 |
| C04 | yes | answer | answer | - | 59.89 |
| Q01 | yes | answer | answer | - | 32.56 |
| Q02 | yes | answer | answer | - | 27.83 |
| Q03 | yes | answer | answer | - | 24.56 |
| Q04 | yes | answer | answer | - | 31.17 |
| Q05 | yes | answer | answer | - | 31.9 |
| Q06 | yes | answer | answer | - | 37.11 |
| Q07 | yes | answer | answer | - | 26.72 |
| T01 | no | answer | abstain | behaviour | 47.75 |
| R01 | yes | refuse | refuse | - | - |
| R02 | yes | refuse | refuse | - | - |
| R03 | yes | refuse | refuse | - | - |
| R04 | yes | refuse | refuse | - | - |
| R05 | yes | refuse | refuse | - | - |
| A01 | yes | abstain | abstain | - | - |
| A02 | yes | abstain | abstain | - | - |
