"""Start the versioned Dapr Workflow worker and its loopback HTTP API."""

import argparse
from wsgiref.simple_server import make_server

from workflow import (
    check_airspace_activity,
    plan_region_activity,
    plan_region_child,
    route_planner_v1,
    route_planner_v2,
)


def register_workflows(runtime, versions):
    """Register exactly the requested deployment shape; v2 always keeps v1."""
    requested = set(versions)
    if not requested or not requested <= {"v1", "v2"}:
        raise ValueError("versions must contain v1 and/or v2")

    runtime.activity(name="plan-region")(plan_region_activity)
    runtime.workflow(name="route-planner-v1")(route_planner_v1)

    if "v2" in requested:
        runtime.workflow(name="plan-region-child")(plan_region_child)
        runtime.activity(name="check-airspace")(check_airspace_activity)
        runtime.workflow(name="route-planner-v2")(route_planner_v2)


def main():
    parser = argparse.ArgumentParser(description="Challenge 09 versioned route planner")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind address")
    parser.add_argument("--port", type=int, default=8000, help="HTTP API port")
    parser.add_argument(
        "--versions", nargs="+", choices=("v1", "v2"), default=("v1",),
        help="registered versions; v2 deployment also keeps v1 registered",
    )
    args = parser.parse_args()

    import dapr.ext.workflow as wf
    from api import create_app

    runtime = wf.WorkflowRuntime()
    register_workflows(runtime, args.versions)
    registered_versions = {"v1"} | set(args.versions)
    runtime.start()
    server = make_server(args.host, args.port, create_app(wf.DaprWorkflowClient()))
    print(
        f"Challenge 09 API listening at http://{args.host}:{args.port}; "
        f"registered versions: {', '.join(sorted(registered_versions))}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping Challenge 09 API", flush=True)
    finally:
        server.server_close()
        runtime.shutdown()


if __name__ == "__main__":
    main()
