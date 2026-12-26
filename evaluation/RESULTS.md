# Results

Made from the saved outputs by `python -m payanam.evaluation report`. Calls, tokens and seconds are averages per case.

## india, model openai/gpt-oss-120b

**Unfinished.** Only the 17 cases that every version has run are compared.

| Version | cases | pass rate | budget violations | missed linked items | plan kept | loss per valid repair | model calls | tokens | seconds | agent turns by rules |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 17 | 24% | 0 | 13 | 74% | 3.01 | 1.8 | 3033 | 2.0 | 0 |
| B | 17 | 65% | 0 | 14 | 73% | 1.48 | 3.6 | 1719 | 2.3 | 0 |
| C | 17 | 94% | 0 | 0 | 79% | 1.14 | 4.2 | 2013 | 2.6 | 0 |

## india (dry run without a model)

**Not an evaluation result.** Every agent used plain rules. This only shows that the runner works.

| Version | cases | pass rate | budget violations | missed linked items | plan kept | loss per valid repair | model calls | tokens | seconds | agent turns by rules |
|---|---|---|---|---|---|---|---|---|---|---|
| B | 24 | 96% | 0 | 0 | 80% | 0.92 | 0.0 | 0 | 0.2 | 72 |
| C | 24 | 100% | 0 | 0 | 82% | 0.63 | 0.0 | 0 | 0.2 | 78 |

