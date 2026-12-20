"""Start the Dapr Workflow worker and loopback-only run endpoint."""

import argparse
from wsgiref.simple_server import make_server

import dapr.ext.workflow as wf

from api import create_app
from workflow import (
    ASSEMBLE_ACTIVITY_NAME,
    CHILD_WORKFLOW_NAME,
    PARENT_WORKFLOW_NAME,
    assemble_activity,
    assemble_crate_child,
    batch_assembly_parent,
)


def register_workflows(runtime):
    runtime.activity(name=ASSEMBLE_ACTIVITY_NAME)(assemble_activity)
    runtime.workflow(name=CHILD_WORKFLOW_NAME)(assemble_crate_child)
    runtime.workflow(name=PARENT_WORKFLOW_NAME)(batch_assembly_parent)


def main():
    parser = argparse.ArgumentParser(description="Challenge 10 batch assembly workflow")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP API bind address")
    parser.add_argument("--port", type=int, default=8000, help="HTTP API port")
    args = parser.parse_args()

    runtime = wf.WorkflowRuntime()
    register_workflows(runtime)
    runtime.start()
    server = make_server(args.host, args.port, create_app(wf.DaprWorkflowClient()))
    print(
        f"Challenge 10 worker ready at http://{args.host}:{args.port}; "
        f"registered {PARENT_WORKFLOW_NAME}, {CHILD_WORKFLOW_NAME}, and {ASSEMBLE_ACTIVITY_NAME}",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping Challenge 10 worker", flush=True)
    finally:
        server.server_close()
        runtime.shutdown()


if __name__ == "__main__":
    main()
