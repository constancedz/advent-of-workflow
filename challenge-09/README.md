# Challenge 09: Firmware Upgrade, Engines Running

Python implementation for [official Challenge 09](https://github.com/diagrid-labs/advent-of-workflow/issues/16), kept in a separate `challenge-09/` directory so Challenge 08 remains untouched. The Python Workflow SDK is `dapr[workflow]>=1.19.0`.

## Expected output

For the challenge input (`R-9`, regions `north` then `east`), both versions must report `totalLegs: 7` (north 4 + east 3). The v1 output says `version: "v1"`; the v2 output says `version: "v2"` and includes a successful airspace result.

## Implementation notes

- The exact registered names are `route-planner-v1` and `route-planner-v2`; v1 is not edited or replaced when v2 is registered.
- Both versions first wait for the empty `dispatch` external event.
- v1 calls the `plan-region` activity once per region, in input order.
- v2 calls `plan-region-child` once per region; each child calls `plan-region`. It then calls `check-airspace` with the SDK `RetryPolicy`.
- `check-airspace` gets its instance ID from `WorkflowActivityContext.workflow_id`, writes its attempt count to Dapr's `statestore` using the ID in the key, fails on attempt 1 and returns `clear` on attempt 2. No in-memory counter is used.
- The API schedules by the exact version name and creates a fresh UUID for each instance. Dispatch always has an empty payload.
- The API binds to `127.0.0.1` only. The only external state access is the required Dapr state API call.

## Run the required versioning sequence

Requirements: Python 3.10+, Dapr CLI and Dapr 1.19+, plus Docker Desktop or Podman for `dapr init`. `dapr init` supplies the local Redis state store (`statestore`). In Windows PowerShell, from this directory:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
dapr init
```

Install/start the local Dev Dashboard following the official instructions in [Challenge 08's README](../challenge-08/README.md) or the [Dev Dashboard project](https://github.com/diagridio/dev-dashboard). The Dashboard is normally at `http://localhost:9090`.

**Phase 1: deploy only v1 and leave it waiting.** Start the worker with v1 only:

```powershell
dapr run --app-id challenge-09-route-planner --dapr-grpc-port 50001 -- python run.py --versions v1
```

In a second PowerShell window, from this directory, run:

```powershell
python exercise.py start-v1
```

This starts the exact `route-planner-v1` workflow, waits for its status to become `RUNNING`, and records its unique ID in the local `run-record.json`. Do not dispatch it and do not purge it.

**Phase 2: ship v2 while that v1 instance is still running.** Stop the first worker with Ctrl+C, then restart it with both versions registered under their own names:

```powershell
dapr run --app-id challenge-09-route-planner --dapr-grpc-port 50001 -- python run.py --versions v1 v2
```

In the second PowerShell window, run:

```powershell
python exercise.py finish --after-restart
```

The helper verifies the earlier v1 instance is still `RUNNING`, starts a fresh v2 instance, sends an empty `dispatch` event to both, waits for completion, verifies both outputs, and records actual outputs and event-history summaries. It deliberately leaves both workflow instances intact for screenshots. If the helper reports that v1 is no longer running, stop; do not claim that the required in-flight upgrade was demonstrated.

## Evidence

In the local Dapr Dev Dashboard, open Workflows, select each of the two instance IDs from `run-record.json`, and capture its **Event History**. The v1 history should show the `route-planner-v1` instance's `plan-region` activity steps and no v2 work. The v2 history should show the `route-planner-v2` instance, child workflow per region, and `check-airspace` activity. Keep the source and `run-record.json` values aligned with the screenshots. Enter the note stored in `run-record.json` (or adjust it truthfully if the actual times differ) in the submission's reviewer-notes field; paste both actual outputs into the form. No screenshot or live-run result is included in this source package.

Do not purge either evidence instance until the screenshots have been saved. Do not submit unless both histories and both outputs have been checked. Submission is a separate leaderboard issue and is not performed by this project.

## Tests

The deterministic tests do not need a running sidecar; they exercise ordering, child-workflow shape, retry policy, state-backed attempt counting, exact-name registration and API routing:

```powershell
python -m unittest discover -s tests -v
```

They do **not** replace a real Dapr run or the dashboard screenshots.

## Optional Diagrid bonus

No Diagrid run is claimed here. The optional bonus requires a separate real run and a screenshot of the v2 workflow graph in the Diagrid console; follow the official [local installation guide](https://docs.diagrid.io/getting-started/local-installation/) if you choose to do it.
