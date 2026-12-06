# CI Config Server

A Python FastAPI configuration extension for Woodpecker CI.

## Features

- Ed25519 HTTP request signature verification
- Jsonnet-to-Woodpecker YAML conversion
- Centralized default configuration
- Repository allowlist
- HTTP 204 passthrough
- Request validation and structured processing logs
- Docker-based deployment

## Endpoints

- GET /health
- POST /ciconfig

The configuration endpoint requires a valid Woodpecker-compatible
HTTP message signature.

## Local development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Create `.env` from `.env.example` and provide a development
Ed25519 public key before starting the application.

```bash
set -a
source .env
set +a

python -m uvicorn app.main:create_app --factory
```

## Testing

```bash
python -m pytest -v
```

## Deployment

Provide the actual Woodpecker public key in:

`keys/woodpecker-public.pem`

The Docker Compose service joins the existing
`woodpecker-network` Docker network.

```bash
docker compose up -d --build
```

## Security

Only trusted, allowlisted repositories should be processed.

Do not commit private keys, credentials or `.env` files.
Do not expose the service directly to the internet.
External Jsonnet imports are disabled.