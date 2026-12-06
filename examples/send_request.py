import sys

from pathlib import Path

import httpx

from cryptography.hazmat.primitives.serialization import (
    load_pem_private_key,
)

from http_message_signatures import (
    HTTPMessageSigner,
    HTTPSignatureKeyResolver,
    algorithms,
)

from app.security import (
    KEY_ID,
    REQUIRED_COMPONENTS,
)


class TestKeyResolver(HTTPSignatureKeyResolver):

    def __init__(self, private_key):
        self.private_key = private_key

    def resolve_private_key(self, key_id: str):

        if key_id != KEY_ID:
            raise ValueError("Unknown key ID")

        return self.private_key


def main():

    request_file = (
        sys.argv[1]
        if len(sys.argv) > 1
        else "examples/request.json"
    )

    body = Path(request_file).read_bytes()

    private_key = load_pem_private_key(
        Path("keys/test-private.pem").read_bytes(),
        password=None,
    )

    signer = HTTPMessageSigner(
        signature_algorithm=algorithms.ED25519,
        key_resolver=TestKeyResolver(private_key),
    )

    request = httpx.Request(
        method="POST",
        url="http://127.0.0.1:8000/ciconfig",
        headers={
            "Content-Type": "application/json",
        },
        content=body,
    )

    signer.sign(
        request,
        key_id=KEY_ID,
        covered_component_ids=REQUIRED_COMPONENTS,
        body=body,
    )

    with httpx.Client(timeout=20) as client:

        response = client.send(request)

        print("HTTP status:", response.status_code)

        if response.content:
            print(response.text)


if __name__ == "__main__":
    main()