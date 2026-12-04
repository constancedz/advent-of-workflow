# Challenge 02 — Assembly Bay Seven

Implementation for [Diagrid Advent of Workflow issue #9](https://github.com/diagrid-labs/advent-of-workflow/issues/9). The workflow schedules one `manufacture` activity per toy, then joins them with Dapr Python's `wf.when_all` and builds the manifest from those returned activity results.

## Files

- `workflow_app.py` — registers the Dapr workflow and activity, starts one instance, prints its instance ID/status/actual serialized output, and optionally stays alive for dashboard inspection.
- `pipeline.py` — catalogue-backed `manufacture` activity, manifest aggregation, and fan-out/fan-in orchestration.
- `input.json` — the issue's fixed `CR-7` input.
- `tests/test_pipeline.py` — offline tests for catalogue values, the expected manifest, schedule-before-join ordering, and Dapr registration names.
- `requirements.txt` — Dapr Python Workflow SDK dependency.

Unknown or malformed toy codes are returned as defective with a placeholder weight of 0 grams, rather than throwing. The challenge's fixed input contains only known codes.

## Expected manifest for the fixed input

```json
{
  "crateId": "CR-7",
  "totalToys": 6,
  "builtCount": 5,
  "builtToys": ["TRAIN", "DOLL", "KITE", "ROBOT", "DRUM"],
  "defectiveToys": ["YOYO"],
  "totalWeightGrams": 5000
}
```

This is the result verified by the offline test driving the real activity functions through the orchestration generator. It is **not** claimed to be output from a Dapr runtime execution.

## Offline tests

From this directory:

```bash
python -m unittest discover -s tests -v
```

The fan-out test asserts all six `call_activity` tasks are created before the single `when_all` barrier and feeds the activity return values into the workflow. This does not create Dapr event history.

## Run with Dapr OSS for the required evidence

Requires Dapr 1.19+, a compatible Python version, Dapr workflow infrastructure (normally `dapr init` with Docker/Podman), and the Dapr Dev Dashboard. The sandbox used to prepare this code has Python 3.14 but no Dapr CLI/runtime, Docker or installed Dapr SDK, so a real workflow run and required screenshot were not produced here.

On a configured machine, from this directory:

```bash
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\\Scripts\\activate
python -m pip install -r requirements.txt
# Install/initialize Dapr and start the Dev Dashboard per the upstream README.
dapr run --app-id assembly-bay-seven -- python workflow_app.py --input input.json --keep-alive
```

The app prints the **actual** completed workflow output and instance ID. Open `http://localhost:9090` → **Workflows** → that instance → **Event History** and screenshot the six `manufacture` scheduling events. Capture them from the run of this repository, with the names matching `assembly_bay_workflow` and `manufacture`. No screenshot is included because no Dapr run was available.

## Optional Diagrid bonus

Not run: a Diagrid account and remote execution were not set up. Do not treat local tests as Diagrid evidence. No submission, registration, or account/payment action was taken.
