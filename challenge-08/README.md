# Challenge 08: Mission Control

Python implementation for [official Challenge 08](https://github.com/diagrid-labs/advent-of-workflow/issues/15). The HTTP API starts a durable launch without waiting for completion, and exposes instance management through the Dapr workflow SDK.

## Expected output

The supplied input has three stage child workflows (`fuel`, `align-gyros`, `warm-engines`) and the final `ignite` child workflow. Therefore **`stagesCompleted` is 4** for a `go` launch. Every child returns `{ "stage": "…", "status": "complete" }`. The two waits between the three configured stages are durable 30-second timers. A `no-go` decision completes as `scrubbed` and does not run `ignite`.

## Run locally

Requirements: Python 3.10+, Dapr CLI and Dapr 1.19+, plus Docker or Podman for `dapr init`.

```sh
python -m venv .venv
# Activate the environment, then:
python -m pip install -r requirements.txt
dapr init
dapr run --app-id mission-control --dapr-grpc-port 50001 -- python run.py
```

The API binds to `127.0.0.1:8000` only. Start the Dapr Dev Dashboard separately; it should discover the running app. No database or external service is used.

### Windows PowerShell setup

Start Docker Desktop first. Install the Dapr CLI with `winget install Dapr.CLI` (or update it with `winget upgrade Dapr.CLI`), then check `dapr --version` and make sure both CLI and runtime are 1.19+. Start Docker Desktop, then open an elevated PowerShell and run `dapr init`. In another PowerShell, install the local Dev Dashboard using its official installer and start it on the default port 9090:

```powershell
iwr -useb https://raw.githubusercontent.com/diagridio/dev-dashboard/main/scripts/install.ps1 | iex
diagrid-dev-dashboard
```

If PowerShell cannot find `diagrid-dev-dashboard` after installation, reopen the terminal so the updated PATH is loaded. From the repository's `challenge-08` folder, create and activate the Python environment and start the app:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
dapr --version
dapr run --app-id mission-control --dapr-grpc-port 50001 -- python run.py
```

Keep the Dapr app running. In another terminal in the same folder, run `python exercise.py`. The run and screenshot-first purge process are described below.

## API

- `POST /launches` — validates input, schedules `launch_workflow`, immediately returns HTTP 202 with `instanceId` and absolute `statusUrl`.
- `GET /launches/{id}` — status and serialized output, when available.
- `GET /launches/{id}/history` — history event IDs/types/names and whether each is a legal rerun point.
- `POST /launches/{id}/pause` — suspends.
- `POST /launches/{id}/resume` — resumes.
- `POST /launches/{id}/terminate` — terminates.
- `POST /launches/{id}/events/go-no-go` with `{"decision":"go"}` or `{"decision":"no-go"}` — raises the external event.
- `POST /launches/{id}/rerun` with `{"eventId": <history event ID>}` — requires a terminal source instance and an event marked rerunnable by the SDK; unknown or non-rerunnable event IDs return 404.
- `POST /launches/{id}/purge` or `DELETE /launches/{id}` — purges a terminal instance.

## Required call order and evidence

Use the HTTP API for the run, not a direct SDK script. From this folder, start the API and then run `python exercise.py`; it makes the required calls through HTTP, writes the actual IDs, outputs and call sequence to `run-record.json`, then exercises terminate and purge on a separate disposable instance. It leaves the successful original and rerun unpurged so there is time to capture their screenshots. To run manually, use the supplied `input.json`:

```sh
curl -i -X POST http://127.0.0.1:8000/launches -H 'Content-Type: application/json' --data @input.json
# Use the returned ID as ID below:
curl http://127.0.0.1:8000/launches/ID
curl -X POST http://127.0.0.1:8000/launches/ID/pause
curl -X POST http://127.0.0.1:8000/launches/ID/resume
curl http://127.0.0.1:8000/launches/ID/history
curl -X POST http://127.0.0.1:8000/launches/ID/events/go-no-go -H 'Content-Type: application/json' --data '{"decision":"go"}'
# Poll the status URL until COMPLETED; the output should say launched and stagesCompleted: 4.
```

After the original finishes, choose the latest `TIMER_CREATED` event with `rerunnable: true`. It is a legal rerun point and preserves the earlier stage and pause/resume history in the rerun. The helper selects it automatically. To do it manually, call:

```sh
curl -X POST http://127.0.0.1:8000/launches/ID/rerun -H 'Content-Type: application/json' --data '{"eventId": EVENT_ID}'
```

The rerun is a new instance. Raise `go-no-go` with `go` for that new ID and wait for `COMPLETED` with `stagesCompleted: 4` too. The helper writes the actual response outputs and ordered API calls to `run-record.json`. In the Dev Dashboard, capture **both Event History views before purging either instance**. Then purge both instances through the API, or run `python exercise.py --purge --confirm-purge` after both screenshots are safely saved.

The successful evidence runs are never terminated. The helper proves terminate on a separate disposable launch, waits for `TERMINATED`, and purges that disposable instance; the call and its ID are written to the notes. The original and rerun remain available for screenshots.

Do not submit until the screenshots and both actual output payloads have been checked. No screenshots or live-run outputs are included in this source package.

## Tests

The standard-library tests run without a Dapr sidecar and exercise workflow orchestration with a fake deterministic context plus HTTP routing against a fake workflow client:

```sh
python -m unittest discover -s tests -v
```

They do not replace the required Dapr OSS run or dashboard screenshots.
