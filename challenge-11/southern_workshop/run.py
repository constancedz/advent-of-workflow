"""Start only the remote activity workers for app ID ``southern-workshop``."""

import time

import dapr.ext.workflow as wf

try:  # Package import in tests; direct import when run.py is the app command.
    from .activities import paint_activity, quality_check_activity
except ImportError:
    from activities import paint_activity, quality_check_activity


def register_workshop(runtime):
    """Register only activities hosted by app B."""
    runtime.activity(name="paint")(paint_activity)
    runtime.activity(name="quality-check")(quality_check_activity)


def main():
    runtime = wf.WorkflowRuntime()
    register_workshop(runtime)
    runtime.start()
    print("southern-workshop activity worker is running", flush=True)
    try:
        while True:
            time.sleep(60)
    except KeyboardInterrupt:
        print("stopping southern-workshop activity worker", flush=True)
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
