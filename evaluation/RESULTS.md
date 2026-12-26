# Results

Made from the saved outputs by `python -m payanam.evaluation report`. Calls, tokens and seconds are averages per case.

## india, model openai/gpt-oss-120b

**Unfinished.** Only the 15 cases that every version has run are compared.

| Version | cases | pass rate | budget violations | missed linked items | plan kept | loss per valid repair | model calls | tokens | seconds | agent turns by rules |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 15 | 27% | 0 | 13 | 75% | 2.86 | 1.9 | 3168 | 2.1 | 0 |
| B | 15 | 60% | 0 | 14 | 74% | 1.45 | 3.7 | 1759 | 2.3 | 0 |
| C | 15 | 93% | 0 | 0 | 81% | 0.98 | 4.1 | 2015 | 2.5 | 0 |

## india (dry run without a model)

**Not an evaluation result.** Every agent used plain rules. This only shows that the runner works.

| Version | cases | pass rate | budget violations | missed linked items | plan kept | loss per valid repair | model calls | tokens | seconds | agent turns by rules |
|---|---|---|---|---|---|---|---|---|---|---|
| B | 24 | 96% | 0 | 0 | 80% | 0.92 | 0.0 | 0 | 0.2 | 72 |
| C | 24 | 100% | 0 | 0 | 82% | 0.63 | 0.0 | 0 | 0.2 | 78 |

