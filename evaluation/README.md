# Evaluation

Three versions repair the same disruptions:

- **A:** one model call per disruption
- **B:** each affected agent gives its first choice, once, without negotiation
- **C:** full Payanam

All see the same rides, hotels and places, and one Python verifier judges them all.

| Test set | Cases | Model |
|---|---|---|
| `india` | 24 trips, 64 disruptions, 2 or 3 in a row | openai/gpt-oss-120b |
| `triptide` | Up to 50, once you have the data | openai/gpt-oss-20b |

## Run a test set

```powershell
.venv\Scripts\python -m payanam.evaluation run india         # shows the estimated calls
.venv\Scripts\python -m payanam.evaluation run india --yes   # approves the set once and starts
.venv\Scripts\python -m payanam.evaluation run india         # each following day, until it is finished
.venv\Scripts\python -m payanam.evaluation report            # writes RESULTS.md
```

It stops when the daily Groq limit is reached and continues from the same place. Everything it needs is saved in `evaluation/results/`.

Do not change the agents, prompts or cases halfway through a set. If you must, delete that set's results file and start again.

The `india` results were made with commit ad93d1b, before worldwide trips were added. That version could cancel a hotel that was still needed. This affects one repair of C (`india-4c`), which the table counts as a pass.

## How to read the results

- **Pass rate:** a case passes only if every disruption in it was repaired without breaking a rule.
- **Budget violations** and **missed linked items** count problems in plans that were delivered. C asks the user instead of delivering a broken plan, so those are failures in its pass rate, not violations.
- **Agent turns by rules** should be 0. Otherwise the model failed and plain rules answered for it.
- The simulated user always accepts the best option.
- We wrote the Indian cases ourselves, and C is built to minimise the same loss that we report. Say both when you present the results.

## TripTide data

On 25 December 2026 the repository named in the paper was not public (404), and the authors' review copy had expired. `backend/payanam/triptide.py` therefore follows the example records printed in the paper and is **untested on real data**.

When you have the files, check their licence, put the `.json` or `.jsonl` files in `evaluation/triptide/`, and run the `triptide` set. It lists every record it cannot convert and why. Transport, accommodation and event disruptions cannot be converted, because the printed records contain no alternative rides or rooms. Do not compare the scores with the paper's.
