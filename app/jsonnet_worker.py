import json
import resource
import sys

import _jsonnet


MAX_OUTPUT_BYTES = 1048576


def reject_import(directory: str, path: str):
    raise RuntimeError(
        "External Jsonnet imports are disabled"
    )


def main() -> None:
    resource.setrlimit(
        resource.RLIMIT_FSIZE,
        (MAX_OUTPUT_BYTES, MAX_OUTPUT_BYTES),
    )

    payload = json.load(sys.stdin)

    result = _jsonnet.evaluate_snippet(
        payload["name"],
        payload["data"],
        import_callback=reject_import,
        max_stack=200,
        max_trace=10,
    )

    encoded = result.encode("utf-8")

    if len(encoded) > MAX_OUTPUT_BYTES:
        raise RuntimeError(
            "Jsonnet output exceeds allowed size"
        )

    sys.stdout.buffer.write(encoded)


if __name__ == "__main__":
    try:
        main()

    except Exception:
        sys.stderr.write("Jsonnet evaluation failed\n")
        sys.exit(1)