# Challenge 10: Power Rationing on Deck Four

This Python Dapr Workflow implementation covers the official `BATCH-19` input.

## What is implemented

- `batch-assembly-parent` starts one `assemble-crate-child` workflow for every crate, schedules all children before waiting, and returns crate results in input order.
- Each child schedules every `assemble` activity before a single fan-in. Its activity input carries the **child workflow instance ID**.
- The `assemble` activity stores an attempt count in Dapr's `statestore`, keyed by both child instance ID and toy. A `ROBOT` fails on attempt one and succeeds on the activity retry.
- `configuration.yaml` sets `spec.workflow.activityConcurrencyLimits` to at most three concurrent activities named `assemble`. This is a Dapr Configuration resource, not an in-code semaphore.
- The `dapr run` command below passes that resource with `--config` so the sidecar loads it.

For the official input, the expected crate weights are C1 4,050 g, C2 2,350 g and C3 4,200 g. The checked batch output is **10,600 g** across 12 items.

## Run on a local machine

Prerequisites: Python 3, Dapr CLI 1.19 or later, Docker running, and a local Dapr installation. Follow steps 1 and 3 in the repository's [setup guide](../README.md) to install Dapr and the local Dev Dashboard. `dapr init` creates the Redis `statestore` used by the activity. The dashboard runs with `diagrid-dev-dashboard` and needs no account or login.

In PowerShell, from this directory:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
dapr init
```

If Dapr is already initialized, you do not need to run `dapr init` again. Start the worker and keep this window open:

```powershell
dapr run --app-id advent-workflow-challenge-10 --config .\configuration.yaml -- python run.py
```

In a second PowerShell window, change to this same directory, activate the environment, and run the official input:

```powershell
.\.venv\Scripts\Activate.ps1
python exercise.py
```

The runner uses a fresh UUID for each parent instance, waits for completion, checks the result against the expected output, and writes the workflow output to `output.json`. It prints the instance ID; keep the worker running while checking the event history.

## Genuine screenshot evidence

Open the Dapr Dev Dashboard at `http://localhost:9090`, select **Workflows**, open the printed parent instance ID, then capture the **Event History** table. The history should show the child workflows and their `assemble` activities. A partial screenshot is fine if the table does not fit. Keep the generated `output.json` result for the submission form; it is not a substitute for the screenshot. No screenshot is included in this source change because the workflow has not been run against a live local Dapr runtime in this workspace.

## Offline tests

From this directory, with the requirements installed:

```powershell
python -m unittest discover -s tests -v
```

No submission issue is opened by this project. Submit only after attaching the real Event History screenshot and pasting the verified output into the official leaderboard form.
