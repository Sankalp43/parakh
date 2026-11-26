**Same 13 reports (356 values), all methods**

| Method | Tests found | Values right | Flag right | Wrong test | Invented numbers | Time / report |
|---|---|---|---|---|---|---|
| Ask the model to read the whole report: Gemma-3-1B | 44% | 42% | 40% | 0 | 1 | 117.3 s |
| Ask the model to read the whole report: Qwen2.5-1.5B | 63% | 61% | 56% | 0 | 1 | 115.9 s |
| Parakh, rules only (no model) | 94% | 93% | 93% | 0 | 0 | 0.6 s |
| Parakh with Gemma-3-1B | 95% | 94% | 94% | 0 | 0 | 6.5 s |
| Parakh with Llama-3.2-3B (default) | 94% | 94% | 94% | 0 | 0 | 9.6 s |

**All 36 reports (860 values)**

| Method | Tests found | Values right | Flag right | Wrong test | Invented numbers | Time / report | Peak RAM |
|---|---|---|---|---|---|---|---|
| Parakh, rules only (no model) | 97% | 96% | 97% | 0 | 0 | 0.4 s | 0.2 GB |
| Parakh with Gemma-3-1B | 98% | 97% | 97% | 0 | 0 | 4.4 s | 1.5 GB |
| Parakh with Qwen2.5-1.5B | 98% | 97% | 97% | 0 | 0 | 4.0 s | 1.5 GB |
| Parakh with Llama-3.2-3B (default) | 98% | 97% | 97% | 0 | 0 | 6.5 s | 3.0 GB |

**Leftover lines: the model's pick vs. what the checks let through (49 lines, 41 of them not a listed test)**

| Model | Said "none" when it should | Wrong picks | Wrong picks the checks stopped |
|---|---|---|---|
| Gemma-3-1B | 0 of 41 | 41 | 41 of 41 |
| Qwen2.5-1.5B | 0 of 41 | 41 | 41 of 41 |
| Llama-3.2-3B | 1 of 41 | 40 | 40 of 40 |