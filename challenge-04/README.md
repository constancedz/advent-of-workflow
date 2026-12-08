# Challenge 04 — Reindeer Telemetry Array

Implementation for [Diagrid Advent of Workflow issue #11](https://github.com/diagrid-labs/advent-of-workflow/issues/11). `monitor_workflow` runs exactly one telemetry check per generation. It uses the registered `read-telemetry` activity, applies both strict thresholds, stops on flight-ready or the cycle budget, and otherwise waits on a three-second Dapr durable timer before calling the SDK's `continue_as_new` with the next cycle and accumulated alerts.

## Files

- `workflow_app.py` registers `monitor_workflow` and `read-telemetry`, schedules the official input, and prints the real instance ID, runtime status and serialized output. `--keep-alive` leaves the host up for dashboard inspection.
- `telemetry_monitor.py` contains the table-backed activity and one-generation workflow. The activity is a plain local function with no database, HTTP call or other service.
- `input.json` is the exact challenge input.
- `tests/test_telemetry_monitor.py` exercises table values, strict thresholds, stop conditions, output and carried state with fake workflow tasks. Offline tests do not claim a live Dapr run.
- `requirements.txt` installs the Dapr Python Workflow extra.

## Expected output, calculated from the challenge table

Cycles 1–3 continue. Cycle 2 raises the heart-rate alert (`91 > 85`); cycle 3 raises the harness-tension alert (`455 > 400`). Cycle 4 is flight-ready, so it stops before the budget of 6. The calculated result is:

```json
{"reindeer":"Comet","cyclesRun":4,"alerts":[{"cycle":2,"metric":"heartRate","value":91},{"cycle":3,"metric":"harnessTension","value":455}],"alertCount":2,"status":"flight-ready"}
```

This is the expected output from the published rules, not a claimed live runtime result. The app prints its actual output after a Dapr run; include that output in the leaderboard submission.

## Offline tests

From this directory:

```bash
python -m unittest discover -s tests -v
```

The fakes check that each nonterminal generation yields one durable timer and continues with the next cycle and all alerts, while terminal generations return the cumulative result. They do not create Dapr event history or prove a live continue-as-new.

## Required local Dapr OSS run and screenshot

A real run and screenshot must come from the linked repository on Connie's own machine. The current workspace does not have the Dapr CLI, Docker or the local Dashboard available, so no runtime run or screenshot is claimed here.

Prerequisites: Python 3.10+, Dapr 1.19+, the Dapr CLI, an initialized Dapr runtime (normally `dapr init` with Docker or Podman running), and the local Dapr Dev Dashboard. The upstream [setup guide](https://github.com/diagrid-labs/advent-of-workflow/blob/main/README.md) gives the current installation steps. The dashboard is at `http://localhost:9090`.

Install the app dependency:

```bash
python -m venv .venv
. .venv/bin/activate                 # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the Dev Dashboard in another terminal, then run the app from this directory:

```bash
dapr run --app-id reindeer-telemetry-array -- python workflow_app.py --keep-alive
```

Wait for the printed `COMPLETED` status and JSON output. In the Dashboard, open **Workflows**, select the printed instance ID, and capture the **Event History** showing a continue-as-new event or the final generation's fresh short history. The registered names are `monitor_workflow` and `read-telemetry`. Keep the screenshot from the actual run; do not substitute the calculated JSON above for evidence.

## Optional Diagrid bonus

Not run here: it requires a Diagrid account and a real workflow execution. If Connie chooses to run it, use the same app and capture the generation's workflow graph under Monitoring > Workflows. The local Dapr OSS run and its Event History screenshot remain required. No leaderboard submission issue has been opened.
