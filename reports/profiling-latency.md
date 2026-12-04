| # | Case | Prompt tokens processed | TTFT (s) | Generation (tokens/s) | Answer tokens | Total (s) |
|---|---|---|---|---|---|---|
| 1 | cold start | 3518 | 81.6 | 3.9 | 116 | 123.8 |
| 2 | warm | 1475 | 32.6 | 4.2 | 227 | 87.0 |
| 3 | warm | 2528 | 56.1 | 4.0 | 119 | 86.4 |
| 4 | warm, comparison | 2759 | 59.0 | 4.3 | 203 | 106.5 |
| 5 | warm, long sources | 1575 | 32.2 | 4.7 | 277 | 91.0 |
| 6 | repeat of #2 | 4 | 1.1 | 4.5 | 227 | 52.0 |

Warm questions: median TTFT 44.3 s, mean generation 4.3 tokens/s, mean prompt 2084 tokens.
'Prompt tokens processed' excludes the part llama.cpp reused from its prompt cache.
