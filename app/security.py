from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from cryptography.hazmat.primitives.serialization import (
    load_pem_public_key,
)
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PublicKey,
)

from fastapi import Request

from http_message_signatures import (
    HTTPMessageVerifier,
    HTTPSignatureKeyResolver,
    algorithms,
)


KEY_ID = "woodpecker-ci-extensions"

REQUIRED_COMPONENTS = (
    "@request-target",
    "content-digest",
)


class WoodpeckerKeyResolver(HTTPSignatureKeyResolver):
    def __init__(self, public_key: Ed25519PublicKey):
        self.public_key = public_key

    def resolve_public_key(self, key_id: str):
        if key_id != KEY_ID:
            raise ValueError("Unknown signature key")

        return self.public_key


class SignatureVerifier:
    def __init__(self, public_key_file: Path):
        key_data = public_key_file.read_bytes()

        public_key = load_pem_public_key(key_data)

        if not isinstance(public_key, Ed25519PublicKey):
            raise ValueError(
                "Expected an Ed25519 public key"
            )

        self.verifier = HTTPMessageVerifier(
            signature_algorithm=algorithms.ED25519,
            key_resolver=WoodpeckerKeyResolver(public_key),
        )

    def verify(
        self,
        request: Request,
        body: bytes,
    ) -> None:
        message = SimpleNamespace(
            method=request.method,
            url=str(request.url),
            headers=request.headers,
        )

        results = self.verifier.verify(
            message,
            body=body,
            max_age=timedelta(minutes=5),
            require_components=REQUIRED_COMPONENTS,
        )

        if len(results) != 1:
            raise ValueError("Unexpected signature count")

        if results[0].body != body:
            raise ValueError("Body was not verified")