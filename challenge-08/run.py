"""Start the Dapr Workflow worker and local Mission Control HTTP API."""

import argparse
from wsgiref.simple_server import make_server

from launch_workflow import launch_workflow, stage_child_workflow


def main():
    parser = argparse.ArgumentParser(description="Challenge 08 Mission Control API")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind address (loopback by default)")
    parser.add_argument("--port", type=int, default=8000, help="HTTP API port")
    args = parser.parse_args()

    import dapr.ext.workflow as wf
    from api import create_app

    runtime = wf.WorkflowRuntime()
    runtime.workflow(name="launch_workflow")(launch_workflow)
    runtime.workflow(name="stage_child_workflow")(stage_child_workflow)
    runtime.start()
    server = make_server(args.host, args.port, create_app(wf.DaprWorkflowClient()))
    print(f"Mission Control API listening at http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping Mission Control API", flush=True)
    finally:
        server.server_close()
        runtime.shutdown()


if __name__ == "__main__":
    main()
