# Challenge 03 — The Nice List Terminal

Implementation for [Diagrid Advent of Workflow issue #10](https://github.com/diagrid-labs/advent-of-workflow/issues/10). The workflow scores a child's deeds with the `score-conduct` activity. A score from 40 through 60 waits for the `verdict` external event and races it against a 30-second Dapr workflow timer. Only the grey band waits.

## Files

- `workflow_app.py` registers `nice_list_workflow` and `score-conduct`, starts a workflow run, optionally raises the operator's event, prints the actual instance ID/status/output, and can stay alive for dashboard inspection.
- `nice_list.py` contains the input-only score activity and the workflow orchestration. The event wait uses the SDK's `wait_for_external_event`; the timeout uses `create_timer`; `when_any` races them.
- `input.json` is the challenge's fixed `C-104` input.
- `tests/test_nice_list.py` exercises score boundaries and both workflow branches without claiming a Dapr runtime run.
- `requirements.txt` installs the Dapr Python Workflow extra.

## Expected outputs from the published rules

The activity total is `20 + 15 - 10 + 25 = 50`, so both runs are in the grey band.

Operator-event run:

```json
{"score": 50, "band": "grey", "verdict": "naughty", "decider": "operator", "giftBudget": 0}
```

Timeout run:

```json
{"score": 50, "band": "grey", "verdict": "nice", "decider": "timeout", "giftBudget": 100}
```

The clear-cut branches use `decider: "automatic"` and do not create an event wait or timer.

## Offline tests

From this directory:

```bash
python -m unittest discover -s tests -v
```

The tests drive the real activity and workflow generator with fake Dapr tasks. They verify the operator and timer branches, expected results, grey-band boundaries, and registration names. They do not create Dapr event history or prove a live durable wait.

## Run on local Dapr OSS for the required evidence

Requires Python 3.10+, Dapr 1.19+, the Dapr CLI and initialized runtime (normally `dapr init` with Docker or Podman running), plus the local Dapr Dev Dashboard. The dashboard setup and current installation commands are in the [upstream Advent of Workflow README](https://github.com/diagrid-labs/advent-of-workflow/blob/main/README.md). The dashboard runs at `http://localhost:9090` and needs no account.

From this directory, install the Python dependency:

```bash
python -m venv .venv
. .venv/bin/activate                 # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the Dev Dashboard in a separate terminal, then run each scenario. Keep each app alive until you have captured that run's event history; press Ctrl+C to stop it before starting the next one.

```bash
dapr run --app-id nice-list-terminal -- python workflow_app.py --mode operator --keep-alive
# Capture Run A, then press Ctrl+C.
dapr run --app-id nice-list-terminal -- python workflow_app.py --mode timeout --keep-alive
# Capture Run B, then press Ctrl+C.
```

Run A raises `{"verdict":"naughty"}` through the workflow client after allowing the workflow to reach its durable wait. Run B sends no event and waits for the 30-second durable timer. The app prints each instance ID and the completed JSON output; retain both outputs for the submission form.

For each run, open **Workflows** in the local Dev Dashboard, select the printed instance ID, and capture the **Event History** showing the verdict event in Run A and the timer firing in Run B. The registered names shown in history are `nice_list_workflow` and `score-conduct`. No screenshots are included here: they must come from actual runs of this linked repository.

## Optional Diagrid bonus

Not run. The optional graph screenshot requires an actual Diagrid workflow execution and account; local unit tests are not Diagrid evidence. No submission issue has been opened.
