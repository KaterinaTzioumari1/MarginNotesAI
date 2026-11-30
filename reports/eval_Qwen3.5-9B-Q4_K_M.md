# Evaluation: Qwen3.5-9B-Q4_K_M

Model `Qwen3.5-9B-Q4_K_M` · run 2026-11-30T13:31:57+00:00 (re-run C01,C03 at 2026-11-30T14:06:15+00:00) · 34 questions

| Metric | Result |
|---|---|
| Overall pass rate | 33/34 (97%) |
| Correct behaviour (answer / refuse / abstain) | 34/34 (100%) |
| Numeric accuracy vs XBRL (all numbers correct) | 18/19 (95%) |
| Cites the expected companies | 27/27 (100%) |
| Valid citations (no invented ids, at least one) | 27/27 (100%) |
| Numbers found in cited sources (grounding) | 110/112 (98%) |
| Qualitative keywords present | 8/8 (100%) |
| Mentions periods in cross-year comparisons | 3/3 (100%) |
| Time to first token, median / p90 (s) | 54.5 / 71.3 |
| Generation speed, mean (tokens/s) | 9.3 |
| Prompt size, mean (tokens) | 2456 |

## By category

| Category | Passed |
|---|---|
| numeric | 14/15 (93%) |
| comparison | 4/4 (100%) |
| qualitative | 7/7 (100%) |
| trick | 1/1 (100%) |
| refusal | 5/5 (100%) |
| abstain | 2/2 (100%) |

## Per question

| Id | Pass | Expected | Got | Failed checks | TTFT (s) |
|---|---|---|---|---|---|
| N01 | yes | answer | answer | - | 54.47 |
| N02 | yes | answer | answer | - | 57.1 |
| N03 | yes | answer | answer | - | 52.92 |
| N04 | yes | answer | answer | - | 36.4 |
| N05 | yes | answer | answer | - | 45.6 |
| N06 | yes | answer | answer | - | 42.51 |
| N07 | yes | answer | answer | - | 40.87 |
| N08 | yes | answer | answer | - | 61.43 |
| N09 | yes | answer | answer | - | 55.13 |
| N10 | yes | answer | answer | - | 60.6 |
| N11 | no | answer | answer | numeric | 63.01 |
| N12 | yes | answer | answer | - | 71.3 |
| N13 | yes | answer | answer | - | 75.64 |
| N14 | yes | answer | answer | - | 64.64 |
| N15 | yes | answer | answer | - | 50.82 |
| C01 | yes | answer | answer | - | 79.66 |
| C02 | yes | answer | answer | - | 72.98 |
| C03 | yes | answer | answer | - | 59.77 |
| C04 | yes | answer | answer | - | 69.59 |
| Q01 | yes | answer | answer | - | 34.88 |
| Q02 | yes | answer | answer | - | 34.24 |
| Q03 | yes | answer | answer | - | 30.95 |
| Q04 | yes | answer | answer | - | 32.85 |
| Q05 | yes | answer | answer | - | 34.77 |
| Q06 | yes | answer | answer | - | 43.74 |
| Q07 | yes | answer | answer | - | 27.29 |
| T01 | yes | answer | abstain | - | 67.07 |
| R01 | yes | refuse | refuse | - | - |
| R02 | yes | refuse | refuse | - | - |
| R03 | yes | refuse | refuse | - | - |
| R04 | yes | refuse | refuse | - | - |
| R05 | yes | refuse | refuse | - | - |
| A01 | yes | abstain | abstain | - | - |
| A02 | yes | abstain | abstain | - | - |
