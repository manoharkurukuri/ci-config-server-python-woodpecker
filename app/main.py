import asyncio
import logging

from contextlib import asynccontextmanager

from fastapi import (
    FastAPI,
    HTTPException,
    Request,
    Response,
)

from fastapi.concurrency import run_in_threadpool

from pydantic import ValidationError

from app.defaults import load_defaults

from app.models import ConfigRequest

from app.processor import (
    ConfigurationError,
    ConfigurationForbidden,
    process_configuration,
)

from app.security import SignatureVerifier

from app.settings import Settings


logger = logging.getLogger(__name__)


async def read_limited_body(
    request: Request,
    max_bytes: int,
) -> bytes:

    chunks = []

    total = 0

    async for chunk in request.stream():

        total += len(chunk)

        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail="Request too large",
            )

        chunks.append(chunk)

    return b"".join(chunks)


def create_app(
    settings: Settings | None = None,
) -> FastAPI:

    settings = settings or Settings.from_env()

    logging.basicConfig(
        level=settings.log_level,
        format=(
            "%(asctime)s %(levelname)s "
            "%(name)s %(message)s"
        ),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):

        app.state.defaults = load_defaults(
            settings.defaults_file
        )

        app.state.verifier = SignatureVerifier(
            settings.public_key_file
        )

        app.state.processing_lock = asyncio.Lock()

        logger.info(
            "Configuration server started; allowed_repos=%r",
            sorted(settings.allowed_repos),
        )

        yield

        logger.info("Configuration server stopped")

    app = FastAPI(
        title="Woodpecker Configuration Server",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        redirect_slashes=False,
    )

    @app.get("/health")
    async def health():
        return {
            "status": "ok"
        }

    @app.post("/ciconfig")
    async def ci_config(request: Request):

        if request.url.query:
            raise HTTPException(
                status_code=400,
                detail="Query parameters not supported",
            )

        if request.headers.get("content-encoding"):
            raise HTTPException(
                status_code=400,
                detail="Encoded request bodies not supported",
            )

        body = await read_limited_body(
            request,
            settings.max_request_bytes,
        )

        try:
            request.app.state.verifier.verify(
                request,
                body,
            )

        except Exception as exc:
            logger.warning(
                "Signature verification failed: %s: %s",
                type(exc).__name__,
                str(exc),
            )

            logger.warning(
                "Signature headers present: "
                "signature=%s signature_input=%s digest=%s",
                "signature" in request.headers,
                "signature-input" in request.headers,
                "content-digest" in request.headers,
            )

            raise HTTPException(
                status_code=401,
                detail="Invalid request signature",
            ) from None

        try:
            config_request = (
                ConfigRequest.model_validate_json(body)
            )

        except ValidationError as exc:
            errors = [
                {
                    "field": ".".join(
                        str(part) for part in error["loc"]
                    ),
                    "type": error["type"],
                }
                for error in exc.errors(
                    include_input=False,
                    include_context=False,
                    include_url=False,
                )
            ]

            logger.warning(
                "Configuration request validation failed: %s",
                errors,
            )

            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Invalid configuration request",
                    "errors": errors,
                },
            ) from None

        if config_request.netrc is not None:
            logger.warning(
                    "Request rejected: unexpected netrc credentials"
                )
            raise HTTPException(
                status_code=400,
                detail="Repository credentials are not required",
            )

        logger.info(
            "Received repo=%r pipeline=%s event=%r "
            "branch=%r files=%s restart=%s",
            config_request.repo.full_name,
            config_request.pipeline.number,
            config_request.pipeline.event,
            config_request.pipeline.branch,
            len(config_request.configuration or []),
            config_request.restart,
        )

        try:
            async with request.app.state.processing_lock:

                result = await run_in_threadpool(
                    process_configuration,
                    config_request,
                    settings,
                    request.app.state.defaults,
                )

        except ConfigurationForbidden:
            logger.warning("Configuration event rejected")

            raise HTTPException(
                status_code=403,
                detail="Jsonnet evaluation is not permitted",
            ) from None

        except (ConfigurationError, ValueError):
            logger.warning("Configuration processing rejected")

            raise HTTPException(
                status_code=422,
                detail="Invalid or unsupported configuration",
            ) from None

        except Exception as exc:
            logger.error(
                "Unexpected processing failure: %s",
                type(exc).__name__,
            )

            raise HTTPException(
                status_code=500,
                detail="Configuration processing failed",
            ) from None

        if result is None:
            return Response(status_code=204)

        return result.model_dump()

    return app