| # | Case | Prompt tokens processed | TTFT (s) | Generation (tokens/s) | Answer tokens | Total (s) |
|---|---|---|---|---|---|---|
| 1 | cold start | 3518 | 129.1 | 3.0 | 118 | 189.9 |
| 2 | warm | 1475 | 47.5 | 3.0 | 270 | 137.2 |
| 3 | warm | 2528 | 83.5 | 2.6 | 96 | 121.1 |
| 4 | warm, comparison | 2759 | 90.3 | 2.8 | 133 | 139.1 |
| 5 | warm, long sources | 1575 | 66.6 | 2.9 | 295 | 170.2 |
| 6 | repeat of #2 | 4 | 48.6 | 2.4 | 270 | 168.1 |

Warm questions: median TTFT 75.1 s, mean generation 2.8 tokens/s, mean prompt 2084 tokens.
'Prompt tokens processed' excludes the part llama.cpp reused from its prompt cache.
