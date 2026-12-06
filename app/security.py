
import hashlib
import hmac
import time
import logging

from pathlib import Path

from fastapi import Request

from http_sf import parse, ser

from cryptography.exceptions import InvalidSignature

from cryptography.hazmat.primitives.serialization import (
    load_pem_public_key,
)

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PublicKey,
)


logger = logging.getLogger(__name__)


KEY_ID = "woodpecker-ci-extensions"

REQUIRED_COMPONENTS = (
    "@request-target",
    "content-digest",
)

MAX_SIGNATURE_AGE = 300

MAX_CLOCK_SKEW = 30


def reject_duplicate(key, context):
    raise ValueError("Duplicate structured field key")


def parse_dictionary(value: str) -> dict:
    return parse(
        value.encode("ascii"),
        tltype="dictionary",
        on_duplicate_key=reject_duplicate,
    )


def get_single_header(
    request: Request,
    name: str,
) -> str:

    values = request.headers.getlist(name)

    if len(values) != 1:
        raise ValueError(
            f"Missing or duplicate {name} header"
        )

    return values[0].strip(" \t")


class SignatureVerifier:

    def __init__(self, public_key_file: Path):

        key_data = public_key_file.read_bytes()

        public_key = load_pem_public_key(key_data)

        if not isinstance(
            public_key,
            Ed25519PublicKey,
        ):
            raise ValueError(
                "Expected an Ed25519 public key"
            )

        self.public_key = public_key

        logger.info(
            "Woodpecker Ed25519 public key loaded"
        )

    def verify(
        self,
        request: Request,
        body: bytes,
    ) -> None:

        # 1. Read the required HTTP headers.

        signature_input = get_single_header(
            request,
            "signature-input",
        )

        signature_header = get_single_header(
            request,
            "signature",
        )

        content_digest = get_single_header(
            request,
            "content-digest",
        )

        # 2. Parse structured HTTP headers.

        inputs = parse_dictionary(signature_input)

        signatures = parse_dictionary(signature_header)

        if len(inputs) != 1 or len(signatures) != 1:
            raise ValueError(
                "Expected exactly one signature"
            )

        label = next(iter(inputs))

        if label not in signatures:
            raise ValueError(
                "Signature label mismatch"
            )

        components, params = inputs[label]

        # 3. Validate the signature's covered fields.

        if not isinstance(components, list):
            raise ValueError(
                "Invalid signature components"
            )

        expected_components = [
            (name, {})
            for name in REQUIRED_COMPONENTS
        ]

        if components != expected_components:
            raise ValueError(
                "Unexpected signed components"
            )

        # 4. Validate key identity.
        #
        # Native Woodpecker requests do not need keyid.
        # Our locally configured public key is trusted.

        if "keyid" in params:

            if params["keyid"] != KEY_ID:
                raise ValueError("Unknown key ID")

        elif label != KEY_ID:

            raise ValueError(
                "Unknown Woodpecker signature label"
            )

        # 5. Validate the signature algorithm.

        if params.get("alg", "ed25519") != "ed25519":
            raise ValueError(
                "Unsupported signature algorithm"
            )

        # 6. Validate signature timestamps.

        created = params.get("created")

        if type(created) is not int:
            raise ValueError(
                "Missing or invalid creation timestamp"
            )

        now = int(time.time())

        if created > now + MAX_CLOCK_SKEW:
            raise ValueError(
                "Signature timestamp is in the future"
            )

        if now - created > MAX_SIGNATURE_AGE:
            raise ValueError("Signature expired")

        if "expires" in params:

            expires = params["expires"]

            if (
                type(expires) is not int
                or expires < created
                or now > expires
            ):
                raise ValueError(
                    "Invalid signature expiration"
                )

        # 7. Verify the request body digest.

        digests = parse_dictionary(content_digest)

        supported_algorithms = {
            "sha-256": hashlib.sha256,
            "sha-512": hashlib.sha512,
        }

        verified_digest = False

        for algorithm, (received, digest_params) in digests.items():

            if algorithm not in supported_algorithms:
                continue

            if (
                not isinstance(received, bytes)
                or digest_params
            ):
                raise ValueError(
                    "Invalid content digest"
                )

            calculated = supported_algorithms[
                algorithm
            ](body).digest()

            if not hmac.compare_digest(
                calculated,
                received,
            ):
                raise ValueError(
                    "Content-Digest mismatch"
                )

            verified_digest = True

        if not verified_digest:
            raise ValueError(
                "No supported content digest"
            )

        # 8. Obtain the original request target.

        raw_path = request.scope.get("raw_path")

        if raw_path is None:
            raise ValueError("Missing request target")

        query = request.scope.get(
            "query_string",
            b"",
        )

        if (
            request.method != "POST"
            or raw_path != b"/ciconfig"
            or query
        ):
            raise ValueError(
                "Unexpected request target"
            )

        request_target = raw_path.decode("ascii")

        # 9. Reconstruct the original signature parameters.
        #
        # Never insert a missing keyid parameter.

        serialized = ser({
            label: (components, params),
        })

        signature_params = serialized.split(
            "=",
            1,
        )[1]

        # 10. Reconstruct the RFC 9421 signature base.

        signature_base = (
            f'"@request-target": {request_target}\n'
            f'"content-digest": {content_digest}\n'
            f'"@signature-params": {signature_params}'
        ).encode("ascii")

        # 11. Extract the binary Ed25519 signature.

        signature_bytes, signature_params_extra = (
            signatures[label]
        )

        if (
            not isinstance(signature_bytes, bytes)
            or len(signature_bytes) != 64
            or signature_params_extra
        ):
            raise ValueError(
                "Invalid Ed25519 signature format"
            )

        # 12. Perform cryptographic verification.

        try:

            self.public_key.verify(
                signature_bytes,
                signature_base,
            )

        except InvalidSignature:

            raise ValueError(
                "Ed25519 cryptographic verification failed"
            ) from None

        logger.info(
            "Signature verification successful; label=%r",
            label,
        )
