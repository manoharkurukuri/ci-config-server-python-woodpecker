FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /srv/app

COPY requirements.txt .

# Jsonnet may need a source build; keep its C++ runtime, not the build tools.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libstdc++6 \
    && python -m pip install \
        --no-cache-dir \
        -r requirements.txt \
    && apt-get purge -y --auto-remove build-essential \
    && rm -rf /var/lib/apt/lists

RUN groupadd --gid 10001 appuser \
    && useradd \
        --uid 10001 \
        --gid 10001 \
        --no-create-home \
        appuser

COPY --chown=10001:10001 app/ app/

COPY --chown=10001:10001 config/ config/

RUN mkdir -p keys \
    && chown 10001:10001 keys

USER 10001:10001

EXPOSE 8000

CMD ["python", "-m", "uvicorn", \
     "app.main:create_app", \
     "--factory", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--limit-concurrency", "16"]