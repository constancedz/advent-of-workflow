# Challenge 01 — The Pneumatic Letter Tube

A small Python Dapr Workflow implementation of the three-step task chain from [official issue #8](https://github.com/diagrid-labs/advent-of-workflow/issues/8). The app code, fixed challenge input, and tests are provided here; no challenge submission is made by these files.

## Files

- `workflow_app.py` — registers the workflow and three distinct Dapr activities, starts the runtime, schedules one instance, waits for completion, and prints its actual serialized result.
- `pipeline.py` — activity logic and the generator-based orchestration.
- `input.json` — the issue's fixed `L-0042` letter.
- `tests/test_pipeline.py` — standard-library unit tests for the rules and activity sequencing/data hand-off.
- `requirements.txt` — the Dapr Workflow SDK extra.

## Expected result for the included input

```json
{
  "letterId": "L-0042",
  "child": "Ada",
  "wishes": ["BIK", "CHM", "PUP"],
  "niceScore": 92,
  "giftCode": "GIFT-BIK-0042"
}
```

Wishes are matched case-insensitively and returned in catalogue order. The nice-list step looks up the child and carries the received wishes forward. The final activity uses the score and wishes it receives; it does not redo either earlier step. Score 70 or above gets `GIFT-{first wish code}-{letter digits}`; lower scores get `COAL-{letter digits}`.

## Run the unit tests (no Dapr or third-party package required)

From this directory:

```bash
python -m unittest discover -s tests -v
```

These tests execute the activity logic, drive the orchestration generator with a fake context that records three schedules and passes each real activity output to the next step, and use a minimal SDK stub to check the app's three activity/one workflow registrations. **This is not a Dapr runtime/workflow execution and does not create Dapr event history.**

## Run with Dapr OSS to produce event history

A real run requires the Dapr Python Workflow SDK plus a working Dapr runtime/sidecar and workflow infrastructure. The configured environment for this task has Python 3.14 but no Dapr SDK, Dapr runtime, or Docker; no SDK or runtime was installed and no real workflow was run here. Check that the Dapr SDK version you choose supports your Python version before installing. Dapr documents the extension as the `dapr[workflow]` extra starting with Dapr 1.19; see the official [Python Workflow SDK installation/API guide](https://docs.dapr.io/developing-applications/sdks/python/python-sdk-extensions/python-workflow-ext/) and [task-chaining example](https://github.com/dapr/python-sdk/blob/main/examples/workflow/task_chaining.py).

On a machine with a compatible Python and Dapr setup, from this directory:

```bash
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\\Scripts\\activate
python -m pip install -r requirements.txt
# Initialize/start Dapr and its workflow dependencies as required by your setup.
dapr run --app-id pneumatic-letter -- python workflow_app.py --input input.json --keep-alive
```

The program prints the workflow instance ID, completion status, and output returned by the completed workflow. A successful run should print `niceScore` 92 and `giftCode` `GIFT-BIK-0042`. With `--keep-alive`, the app and its sidecar stay available after completion while you inspect the instance; stop them with Ctrl+C after taking the screenshot. The printed instance ID is the one to inspect.

### Capture the required event-history screenshot

1. Start/update the Dapr Dev Dashboard following the [challenge repository README](https://github.com/diagrid-labs/advent-of-workflow/blob/main/README.md), then open `http://localhost:9090`.
2. Open **Workflows**, select the just-printed instance ID, and scroll to **Event History**.
3. Capture the history showing `extract_wishes`, then `check_nice_list`, then `assign_gift`. Attach that screenshot to the appropriate submission issue only if/when you choose to submit. The source registers those same three names.

A passing local unit test is useful logic coverage, but only an actual Dapr run can produce the requested dashboard evidence. Do not present the unit-test output as a workflow event-history screenshot or as proof that the runtime ran.

## Optional Diagrid bonus

The issue describes a separate optional run on Diagrid. If you choose to pursue it, run this same workflow on Diagrid and capture **Monitoring > Workflows > [instance]** with the three-activity graph. A local test or an OSS screenshot is not proof of a Diagrid run. No Diagrid account, execution, or submission was attempted for this task.
