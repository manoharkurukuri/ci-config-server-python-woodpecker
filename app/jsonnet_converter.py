import json
import os
import subprocess
import sys
import tempfile


MAX_OUTPUT_BYTES = 1048576


class JsonnetConversionError(ValueError):
    pass


def convert_jsonnet(
    name: str,
    source: str,
    timeout: int,
) -> dict:

    payload = json.dumps(
        {
            "name": name,
            "data": source,
        }
    ).encode("utf-8")

    try:
        with tempfile.TemporaryFile() as output:

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "app.jsonnet_worker",
                ],
                input=payload,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
                env={
                    "PATH": os.defpath,
                    "PYTHONUTF8": "1",
                },
            )

            if result.returncode != 0:
                raise JsonnetConversionError(
                    "Jsonnet evaluation failed"
                )

            output.seek(0)

            raw = output.read(MAX_OUTPUT_BYTES + 1)

    except subprocess.TimeoutExpired:
        raise JsonnetConversionError(
            "Jsonnet evaluation timed out"
        ) from None

    if len(raw) > MAX_OUTPUT_BYTES:
        raise JsonnetConversionError(
            "Jsonnet output exceeds size limit"
        )

    try:
        workflow = json.loads(raw)

    except (json.JSONDecodeError, UnicodeDecodeError):
        raise JsonnetConversionError(
            "Invalid Jsonnet evaluation output"
        ) from None

    if not isinstance(workflow, dict):
        raise JsonnetConversionError(
            "Jsonnet must produce a workflow object"
        )

    return workflow