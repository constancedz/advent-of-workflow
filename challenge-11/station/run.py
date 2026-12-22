"""Start the workflow worker for app ID ``station``."""

import time

import dapr.ext.workflow as wf

try:  # Package import in tests; direct import when run.py is the app command.
    from .workflow import WORKFLOW_NAME, station_shipment_workflow
except ImportError:
    from workflow import WORKFLOW_NAME, station_shipment_workflow


def register_station(runtime):
    """Register only the workflow hosted by app A."""
    runtime.workflow(name=WORKFLOW_NAME)(station_shipment_workflow)


def main():
    runtime = wf.WorkflowRuntime()
    register_station(runtime)
    runtime.start()
    print("station workflow worker is running", flush=True)
    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        print("stopping station workflow worker", flush=True)
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
