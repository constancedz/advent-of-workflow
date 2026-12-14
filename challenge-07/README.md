# Challenge 07: Sleigh Bay Rollback

This Python Dapr Workflow reserves toy stock, a wrapping line, a sleigh bay and a pilot in sequence. Each reservation is scheduled with a Dapr SDK retry policy. If a reservation still fails after its retries, the workflow releases only completed reservations, in reverse order, and returns a `compensated` result.

## Prerequisites

Install Dapr 1.19 or newer and its CLI using the [official Dapr CLI setup](https://docs.dapr.io/getting-started/install-dapr-cli/). Have Docker or Podman running, then check the CLI version and initialize Dapr locally:

```sh
dapr --version
dapr init
```

Also install Python 3.10+ and the local Dapr Dev Dashboard. On Windows, install the dashboard from PowerShell:

```powershell
iwr -useb https://raw.githubusercontent.com/diagridio/dev-dashboard/main/scripts/install.ps1 | iex
```

Open a new terminal and run `diagrid-dev-dashboard`. It serves the dashboard at `http://localhost:9090`.

## Run locally

From this directory, install dependencies and start the app with a Dapr sidecar.

### macOS / Linux

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
dapr run --app-id sleigh-bay-rollback -- python workflow_app.py --keep-alive
```

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
dapr run --app-id sleigh-bay-rollback -- python workflow_app.py --keep-alive
```

In the Dev Dashboard, select **Workflows**, open the printed instance ID, then capture the **Event History** showing the reservations, failed pilot activity and release activities. Stop the app with Ctrl+C after taking the screenshot.

## Expected output for `input.json`

The first three reservations succeed. The pilot activity is retried by the workflow runtime and then exhausts its policy because `pilotAvailable` is false. The result should be:

```json
{
  "bookingId": "BK-12",
  "status": "compensated",
  "failedStep": "assign-pilot",
  "completedSteps": ["reserve-stock", "reserve-wrapping-line", "reserve-sleigh-bay"],
  "compensations": ["release-sleigh-bay", "release-wrapping-line", "release-stock"],
  "compensationsRun": 3
}
```

The source declares a retry policy for each reservation call. Offline tests check orchestration and output, but a real Dapr run and the dashboard screenshot must be captured on the machine running the local dashboard.
