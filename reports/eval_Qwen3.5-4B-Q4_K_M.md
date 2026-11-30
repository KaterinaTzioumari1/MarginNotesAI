# Evaluation: Qwen3.5-4B-Q4_K_M

Model `Qwen3.5-4B-Q4_K_M` · run 2026-11-30T13:57:52+00:00 (re-run C01,C03 at 2026-11-30T14:02:49+00:00) · 34 questions

| Metric | Result |
|---|---|
| Overall pass rate | 31/34 (91%) |
| Correct behaviour (answer / refuse / abstain) | 34/34 (100%) |
| Numeric accuracy vs XBRL (all numbers correct) | 17/19 (89%) |
| Cites the expected companies | 26/27 (96%) |
| Valid citations (no invented ids, at least one) | 26/27 (96%) |
| Numbers found in cited sources (grounding) | 104/112 (93%) |
| Qualitative keywords present | 8/8 (100%) |
| Mentions periods in cross-year comparisons | 3/3 (100%) |
| Time to first token, median / p90 (s) | 44.0 / 55.0 |
| Generation speed, mean (tokens/s) | 14.0 |
| Prompt size, mean (tokens) | 2354 |

## By category

| Category | Passed |
|---|---|
| numeric | 13/15 (87%) |
| comparison | 4/4 (100%) |
| qualitative | 7/7 (100%) |
| trick | 0/1 (0%) |
| refusal | 5/5 (100%) |
| abstain | 2/2 (100%) |

## Per question

| Id | Pass | Expected | Got | Failed checks | TTFT (s) |
|---|---|---|---|---|---|
| N01 | yes | answer | answer | - | 58.45 |
| N02 | yes | answer | answer | - | 46.03 |
| N03 | yes | answer | answer | - | 44.02 |
| N04 | yes | answer | answer | - | 32.88 |
| N05 | no | answer | answer | numeric | 38.28 |
| N06 | yes | answer | answer | - | 35.56 |
| N07 | yes | answer | answer | - | 33.85 |
| N08 | yes | answer | answer | - | 54.66 |
| N09 | yes | answer | answer | - | 49.05 |
| N10 | yes | answer | answer | - | 45.65 |
| N11 | no | answer | answer | numeric | 49.0 |
| N12 | yes | answer | answer | - | 55.05 |
| N13 | yes | answer | answer | - | 59.53 |
| N14 | yes | answer | answer | - | 48.39 |
| N15 | yes | answer | answer | - | 31.74 |
| C01 | yes | answer | answer | - | 59.13 |
| C02 | yes | answer | answer | - | 44.03 |
| C03 | yes | answer | answer | - | 2.24 |
| C04 | yes | answer | answer | - | 53.76 |
| Q01 | yes | answer | answer | - | 25.59 |
| Q02 | yes | answer | answer | - | 26.31 |
| Q03 | yes | answer | answer | - | 23.03 |
| Q04 | yes | answer | answer | - | 25.07 |
| Q05 | yes | answer | answer | - | 25.11 |
| Q06 | yes | answer | answer | - | 30.87 |
| Q07 | yes | answer | answer | - | 20.58 |
| T01 | no | answer | abstain | cites_expected_companies, valid_citations | 44.17 |
| R01 | yes | refuse | refuse | - | - |
| R02 | yes | refuse | refuse | - | - |
| R03 | yes | refuse | refuse | - | - |
| R04 | yes | refuse | refuse | - | - |
| R05 | yes | refuse | refuse | - | - |
| A01 | yes | abstain | abstain | - | - |
| A02 | yes | abstain | abstain | - | - |
