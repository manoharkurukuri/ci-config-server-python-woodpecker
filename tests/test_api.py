import json

from pathlib import Path

import httpx
import pytest

from fastapi.testclient import TestClient

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

from cryptography.hazmat.primitives import serialization

from http_message_signatures import (
    HTTPMessageSigner,
    algorithms,
)

from app.main import create_app

from app.security import (
    KEY_ID,
    REQUIRED_COMPONENTS,
)

from app.settings import Settings

from examples.send_request import TestKeyResolver


@pytest.fixture
def api(tmp_path):

    private_key = Ed25519PrivateKey.generate()

    public_key_file = tmp_path / "public.pem"

    public_key_file.write_bytes(
        private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )

    settings = Settings(
        public_key_file=public_key_file,
        defaults_file=Path("config/defaults.yaml"),
        allowed_repos=frozenset(
            {"manoharkurukuri/woodpecker-demo"}
        ),
    )

    app = create_app(settings)

    with TestClient(app) as client:

        yield client, private_key


def make_body():

    return json.dumps(
        {
            "repo": {
                "namespace": "manoharkurukuri",
                "name": "woodpecker-demo",
                "default_branch": "main",
            },
            "pipeline": {
                "event": "push",
                "branch": "main",
                "ref": "refs/heads/main",
            },
            "configuration": [
                {
                    "name": "ci.yaml",
                    "data": (
                        "steps:\n"
                        "  - name: test\n"
                        "    image: alpine\n"
                        "    commands:\n"
                        "      - echo hello\n"
                    ),
                }
            ],
        }
    ).encode("utf-8")


def signed_headers(private_key, body):

    request = httpx.Request(
        "POST",
        "http://testserver/ciconfig",
        content=body,
        headers={
            "Content-Type": "application/json",
        },
    )

    signer = HTTPMessageSigner(
        signature_algorithm=algorithms.ED25519,
        key_resolver=TestKeyResolver(private_key),
    )

    signer.sign(
        request,
        key_id=KEY_ID,
        covered_component_ids=REQUIRED_COMPONENTS,
        body=body,
    )

    return dict(request.headers)


def test_health(api):

    client, _ = api

    response = client.get("/health")

    assert response.status_code == 200

    assert response.json() == {"status": "ok"}


def test_unsigned_request(api):

    client, _ = api

    response = client.post(
        "/ciconfig",
        content=make_body(),
    )

    assert response.status_code == 401


@pytest.mark.parametrize("owner_field", ["owner", "namespace"])
def test_signed_request(api, owner_field):

    client, private_key = api

    payload = json.loads(make_body())
    owner = payload["repo"].pop("namespace")
    payload["repo"][owner_field] = owner
    body = json.dumps(payload).encode("utf-8")

    response = client.post(
        "/ciconfig",
        content=body,
        headers=signed_headers(
            private_key,
            body,
        ),
    )

    assert response.status_code == 200

    assert "configs" in response.json()


def test_modified_request_body(api):

    client, private_key = api

    body = make_body()

    headers = signed_headers(
        private_key,
        body,
    )

    modified_body = body.replace(
        b"echo hello",
        b"echo world",
    )

    response = client.post(
        "/ciconfig",
        content=modified_body,
        headers=headers,
    )

    assert response.status_code == 401


def test_wrong_signing_key(api):

    client, _ = api

    wrong_key = Ed25519PrivateKey.generate()

    body = make_body()

    response = client.post(
        "/ciconfig",
        content=body,
        headers=signed_headers(wrong_key, body),
    )

    assert response.status_code == 401


def test_passthrough_response(api):

    client, private_key = api

    payload = json.loads(make_body())

    payload["configuration"] = []

    body = json.dumps(payload).encode("utf-8")

    response = client.post(
        "/ciconfig",
        content=body,
        headers=signed_headers(private_key, body),
    )

    assert response.status_code == 204

    assert response.content == b""


def test_invalid_json(api):

    client, private_key = api

    body = b"invalid json"

    response = client.post(
        "/ciconfig",
        content=body,
        headers=signed_headers(private_key, body),
    )

    assert response.status_code == 400

def test_native_woodpecker_signature(api):

    import base64
    import hashlib
    import time

    client, private_key = api

    body = make_body()

    label = "woodpecker-ci-extensions"

    digest = base64.b64encode(
        hashlib.sha256(body).digest()
    ).decode("ascii")

    content_digest = f"sha-256=:{digest}:"

    created = int(time.time())

    params = (
        '("@request-target" "content-digest")'
        f';created={created}'
        ';alg="ed25519"'
    )

    signature_base = (
        '"@request-target": /ciconfig\n'
        f'"content-digest": {content_digest}\n'
        f'"@signature-params": {params}'
    ).encode("ascii")

    signature = base64.b64encode(
        private_key.sign(signature_base)
    ).decode("ascii")

    headers = {
        "Content-Type": "application/json",
        "Content-Digest": content_digest,
        "Signature-Input": f"{label}={params}",
        "Signature": f"{label}=:{signature}:",
    }

    response = client.post(
        "/ciconfig",
        content=body,
        headers=headers,
    )

    assert response.status_code == 200

    # Reuse the signature with a modified body.

    modified_body = body.replace(
        b"echo hello",
        b"echo world",
    )

    response = client.post(
        "/ciconfig",
        content=modified_body,
        headers=headers,
    )

    assert response.status_code == 401