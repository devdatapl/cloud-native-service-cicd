# syntax=docker/dockerfile:1.7

# ---- build stage: resolve dependencies once, keep compilers out of the runtime image
FROM python:3.13-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ---- runtime stage
FROM python:3.13-slim AS runtime

ARG APP_VERSION=dev
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.title="shop-api" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_VERSION=${APP_VERSION} \
    GIT_SHA=${GIT_SHA}

# Fixed non-root UID so Kubernetes can enforce runAsNonRoot. Files are
# world-readable, so the image also runs under OpenShift's random UIDs.
RUN groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 # pip is not needed at runtime; it also ships vendored urllib3/msgpack that Trivy flags.
 && python -m pip uninstall --yes pip setuptools wheel

WORKDIR /srv
COPY --from=builder /install /usr/local
COPY app ./app

USER 10001
EXPOSE 8080
ENTRYPOINT ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log"]
