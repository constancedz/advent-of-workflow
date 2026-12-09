# Challenge 05 — The District Relay

Implementation for [Diagrid Advent of Workflow issue #12](https://github.com/diagrid-labs/advent-of-workflow/issues/12). `station_plan_workflow` starts one `district_plan_workflow` child for every district, waits for each child, keeps the returned district plans in input order, and totals the values returned by those children. Each child schedules `load-roster`, `allocate-capacity`, and `seal-manifest` as three Dapr activities.

## Files

- `workflow_app.py` registers both workflow functions and all three activities, starts the official input, and prints the instance ID, runtime status, and actual serialized output. `--keep-alive` leaves the host up for dashboard inspection.
- `district_relay.py` contains the child workflow, parent workflow, and deterministic plain-function activities. The activities do not call a database, HTTP endpoint, or other service.
- `input.json` is the exact challenge input.
- `tests/test_district_relay.py` checks the activity rules, three activity calls inside each child, child workflow calls from the parent, input order, child-result aggregation, expected numbers, and registered names. Offline tests do not claim a live Dapr run.
- `requirements.txt` installs the Dapr Python Workflow extra.

## Expected output, calculated from the challenge rules

- North Ridge: `ceil(120 / 50) = 3` sleigh loads.
- Glacier Bay: `ceil(75 / 50) = 2` sleigh loads.
- Aurora Flats: `ceil(210 / 50) = 5` sleigh loads.
- Total households: `405`; `totalSleighLoads`: **10**.

The expected result is:

```json
{"planId":"PLAN-24","districts":[{"district":"north-ridge","households":120,"sleighLoads":3,"manifestId":"MAN-north-ridge"},{"district":"glacier-bay","households":75,"sleighLoads":2,"manifestId":"MAN-glacier-bay"},{"district":"aurora-flats","households":210,"sleighLoads":5,"manifestId":"MAN-aurora-flats"}],"totalHouseholds":405,"totalSleighLoads":10}
```

This is the result calculated from the published rules, not a claimed live runtime result. The app prints the actual output after a Dapr run; include that run's output in the leaderboard submission.

## Offline tests

From this directory:

```bash
python -m unittest discover -s tests -v
```

The tests use fake workflow tasks to exercise orchestration without Dapr. They do not create child workflow instances, event history, or prove a live Dapr run.

## Required local Dapr OSS run and screenshot

A real run and screenshot must come from the linked repository on Connie's own machine. This workspace has no Dapr CLI, Dapr runtime, Docker, or local Dev Dashboard, so no live run or screenshot is claimed here.

Prerequisites: Python 3.10+, Dapr 1.19+, the Dapr CLI, an initialized Dapr runtime (normally `dapr init` with Docker or Podman running), and the Dev Dashboard. The upstream [setup guide](https://github.com/diagrid-labs/advent-of-workflow/blob/main/README.md) has the installation steps. The dashboard is at `http://localhost:9090`.

Install the app dependency in this directory:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Start the Dev Dashboard in a second terminal, then run the app from this directory:

```powershell
dapr run --app-id district-relay -- python workflow_app.py --keep-alive
```

Wait for `Workflow status: COMPLETED` and the JSON output. In the Dashboard, open **Workflows**, select the printed **parent** instance ID, scroll to **Event History**, and capture the child workflows being started and completed. Keep the screenshot from this actual run; do not substitute the calculated JSON above for evidence.

## Optional Diagrid bonus

Not run here: the workspace has no Diagrid CLI or authenticated Diagrid account, and no separate account has been created. A real Diagrid run is optional; if Connie chooses to do it, use the same app and capture the parent's workflow graph under Monitoring > Workflows. The Dapr OSS run and its Event History screenshot remain required. No leaderboard submission issue has been opened.
