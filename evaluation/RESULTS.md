# Results

Made from the saved outputs by `python -m payanam.evaluation report`. Calls, tokens and seconds are averages per case.

## india (dry run without a model)

**Not an evaluation result.** Every agent used plain rules. This only shows that the runner works.

| Version | cases | pass rate | budget violations | missed linked items | plan kept | loss per valid repair | model calls | tokens | seconds | agent turns by rules |
|---|---|---|---|---|---|---|---|---|---|---|
| B | 24 | 96% | 0 | 0 | 80% | 0.92 | 0.0 | 0 | 0.2 | 72 |
| C | 24 | 100% | 0 | 0 | 82% | 0.63 | 0.0 | 0 | 0.2 | 78 |

