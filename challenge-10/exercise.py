"""Run the official batch through the local Dapr-backed Challenge 10 worker."""

import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from workflow import expected_batch_output

HERE = Path(__file__).resolve().parent
INPUT_PATH = HERE / "input.json"
OUTPUT_PATH = HERE / "output.json"
RUN_URL = "http://127.0.0.1:8000/run"


def main():
    batch = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    request = Request(
        RUN_URL,
        data=json.dumps(batch).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=150) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"Workflow request failed ({exc.code}): {detail}") from exc
    except (URLError, TimeoutError) as exc:
        raise SystemExit(
            "Could not reach the local worker. Start run.py with Dapr first, then retry."
        ) from exc

    output = result.get("output")
    if result.get("status") != "COMPLETED" or output != expected_batch_output(batch):
        raise SystemExit("The run did not return the verified expected result.")

    OUTPUT_PATH.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(f"Instance ID: {result['instanceId']}")
    print(f"Status: {result['status']}")
    print("Verified workflow output (saved to output.json):")
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
