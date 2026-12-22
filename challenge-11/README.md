# Challenge 11: The Second Workshop

Python implementation of the official `SH-21` workflow. App A (`station`) owns the workflow; app B (`southern-workshop`) alone registers `paint` and `quality-check`.

## Requirement coverage

- `station-shipment` schedules one `paint` activity per toy with `app_id="southern-workshop"`, a declared SDK retry policy, then fans in with `wf.when_all`.
- The workflow races the `shipment-confirmed` external event against a Dapr durable timer. The timer path continues with carrier `unconfirmed`.
- It schedules `quality-check` in `southern-workshop` with a cross-app activity call.
- Each `paint` attempt reads and writes Dapr `statestore`, using `workflow instance ID + toy` as the key. The workflow ID is passed in each paint input. `KITE` saves attempt 1 before throwing; the SDK retry then reads that saved count.
- The station process registers only the workflow; the southern-workshop process registers only the two activities. Both use their own Dapr app ID and the same local Dapr installation/default `statestore`.

For the provided input, `paintAttempts` is **4**: `TRAIN` 1 + `DOLL` 1 + `KITE` 2.

## Run locally on Windows

Prerequisites: Python 3.10+, Dapr CLI/runtime 1.19+, Docker running, and the Dapr Dev Dashboard. From this directory in PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
dapr init
```

Skip `dapr init` if the local Dapr installation is already initialized and its Redis `statestore` is running. Open two more PowerShell windows, activate the same `.venv` in each, and start the workers from separate directories.

**Window 1, station:**

```powershell
Set-Location station
dapr run --app-id station --dapr-http-port 3500 --dapr-grpc-port 50001 -- python run.py
```

**Window 2, southern workshop:**

```powershell
Set-Location southern_workshop
dapr run --app-id southern-workshop --dapr-http-port 3501 --dapr-grpc-port 50002 -- python run.py
```

Keep both running. In a third PowerShell window, from this directory, activate `.venv` and run:

```powershell
python exercise.py
```

The runner schedules a fresh UUID workflow instance, raises `shipment-confirmed` with `polar-express`, waits up to 180 seconds, verifies the actual workflow output against the challenge rules, and writes `run-record.json` only after that verification. A new ID on every run prevents old state counters from contaminating the result.

The repository includes `dapr.yaml` for Dapr CLI versions/platforms that support multi-app run files (`dapr run -f .` from this directory). On Windows, the two-terminal commands above are the fallback if the CLI does not support that mode.

## Expected verified output

The runner expects this output shape (paint order follows the input):

```json
{
  "shipmentId": "SH-21",
  "paintedToys": [
    {"toy": "TRAIN", "colour": "red", "paintedBy": "southern-workshop", "attempts": 1},
    {"toy": "DOLL", "colour": "red", "paintedBy": "southern-workshop", "attempts": 1},
    {"toy": "KITE", "colour": "red", "paintedBy": "southern-workshop", "attempts": 2}
  ],
  "carrier": "polar-express",
  "qualityCheck": {"passed": true, "checkedBy": "southern-workshop"},
  "paintAttempts": 4
}
```

## Genuine screenshot evidence

After a real run, open the Dapr Dev Dashboard at `http://localhost:9090`. In **Workflows**, open the printed instance ID and capture its **Event History** table. Also capture the app list showing both `station` and `southern-workshop` running. The screenshots must come from the actual local run; this source tree does not contain fabricated or pre-filled screenshots. Paste the verified `output` from `run-record.json` into the leaderboard submission form alongside the screenshots. No submission is opened by this project.

## Offline tests

From this directory with the requirements installed:

```powershell
python -m unittest discover -s tests -v
```

The tests cover cross-app targets, fan-out/fan-in, the event/timer branches, retry declaration, state-store keying and persistence, and app registration separation. These tests do not substitute for a live Dapr run or Dashboard evidence.
