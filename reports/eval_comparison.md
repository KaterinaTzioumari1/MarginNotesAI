# Model comparison

| Metric | v1-before-retrieval-fix_Qwen3.5-4B-Q4_K_M | Qwen3.5-4B-Q4_K_M | Qwen3.5-9B-Q4_K_M |
|---|---|---|---|
| Overall pass rate | 25/34 (74%) | 31/34 (91%) | 33/34 (97%) |
| Correct behaviour (answer / refuse / abstain) | 31/34 (91%) | 34/34 (100%) | 34/34 (100%) |
| Numeric accuracy vs XBRL (all numbers correct) | 11/17 (65%) | 17/19 (89%) | 18/19 (95%) |
| Cites the expected companies | 24/24 (100%) | 26/27 (96%) | 27/27 (100%) |
| Valid citations (no invented ids, at least one) | 24/24 (100%) | 26/27 (96%) | 27/27 (100%) |
| Numbers found in cited sources (grounding) | 82/88 (93%) | 104/112 (93%) | 110/112 (98%) |
| Qualitative keywords present | 7/7 (100%) | 8/8 (100%) | 8/8 (100%) |
| Mentions periods in cross-year comparisons | 3/3 (100%) | 3/3 (100%) | 3/3 (100%) |
| Time to first token, median / p90 (s) | 33.2 / 54.3 | 44.0 / 55.0 | 54.5 / 71.3 |
| Generation speed, mean (tokens/s) | 12.9 | 14.0 | 9.3 |
| Prompt size, mean (tokens) | 1639 | 2354 | 2456 |
