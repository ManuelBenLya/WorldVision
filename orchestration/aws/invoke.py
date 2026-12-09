"""Run a pipeline function now and wait for it: ``make aws-run FN=transform EVENT='{...}'``.

Prints the function's result and the end of its log, including Lambda's REPORT line
(duration and memory used). Uses boto3 rather than the AWS CLI, whose invoke options
differ between versions 1 and 2.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys

import boto3
from botocore.config import Config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("function", help="ingest, transform or slow_sources")
    parser.add_argument("event", nargs="?", default="{}", help="JSON event")
    parser.add_argument("--log-lines", type=int, default=15)
    args = parser.parse_args(argv)
    json.loads(args.event)  # fail here, not in Lambda, on malformed JSON

    # A transformation can take up to 15 minutes; never retry a run.
    config = Config(read_timeout=960, retries={"max_attempts": 0})
    response = boto3.client("lambda", config=config).invoke(
        FunctionName=f"worldvision-{args.function.replace('_', '-')}",
        Payload=args.event.encode(),
        LogType="Tail",
    )
    print(response["Payload"].read().decode())
    log = base64.b64decode(response.get("LogResult", "")).decode(errors="replace")
    print("\n".join(log.splitlines()[-args.log_lines :]), file=sys.stderr)
    return 1 if response.get("FunctionError") else 0


if __name__ == "__main__":
    sys.exit(main())
