# Challenge 07: Sleigh Bay Rollback

This Python Dapr Workflow reserves toy stock, a wrapping line, a sleigh bay and a pilot in sequence. Each reservation is scheduled with a Dapr SDK retry policy. If a reservation still fails after its retries, the workflow releases only completed reservations, in reverse order, and returns a `compensated` result.

## Run locally

Prerequisites: Dapr 1.19 or newer, the Dapr CLI, Python 3.10+, and the Dapr Dev Dashboard. The workflow activities are pure input-based functions and need no state store or external service.

From this directory, install dependencies and start the app with a Dapr sidecar:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
dapr run --app-id sleigh-bay-rollback -- python workflow_app.py --keep-alive
```

On Windows PowerShell, activate with `.venv\\Scripts\\Activate.ps1`. Open the Dev Dashboard at `http://localhost:9090`, select **Workflows**, open the printed instance ID, then capture the **Event History** showing the reservations, failed pilot activity and release activities. Stop the app with Ctrl+C after taking the screenshot.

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

The source declares the retry policy for each reservation call. Offline tests check orchestration and output, but a real Dapr run and the dashboard screenshot must be captured on the machine running the local dashboard.
