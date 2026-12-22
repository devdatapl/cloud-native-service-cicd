# cloud-native-service-cicd

A small Python service (`shop-api`) with a production-style delivery pipeline:
tests, static analysis, secret scanning, image scanning, SBOM, keyless signing,
build provenance and automatic hand-off to a GitOps repository.

The service itself is intentionally simple. The point of the repository is
**how code becomes a trusted, deployable artifact**.

> Part of a portfolio of connected repositories. The image built here is deployed by
> [`gitops-kubernetes-platform`](https://github.com/devdatapl/gitops-kubernetes-platform), observed by
> [`observability-otel-stack`](https://github.com/devdatapl/observability-otel-stack) and verified at admission
> time by the Kyverno signature policy.

![Output of the checks in cloud-native-service-cicd](docs/images/demo.png)

*From source code to a signed image. From the CI log, shortened.*

## Pipeline

```mermaid
flowchart LR
    PR[Pull request] --> L[ruff + pytest<br/>coverage ≥ 80%]
    PR --> H[hadolint]
    PR --> S[gitleaks<br/>trivy fs]
    L --> B[buildx build<br/>load locally]
    H --> B
    S --> B
    B --> T[trivy image<br/>HIGH/CRITICAL = fail]
    T --> SB[SBOM<br/>SPDX]
    SB -->|main / tag only| P[push to GHCR]
    P --> C[cosign sign<br/>keyless OIDC]
    C --> A[build provenance<br/>attestation]
    A --> D[repository_dispatch<br/>→ GitOps PR]
```

## What this demonstrates

| Area | Implementation |
|---|---|
| CI/CD | GitHub Actions, path to production on `main`, semver releases on tags |
| Testing | Unit tests with FastAPI `TestClient`, coverage gate, parametrised validation tests |
| Code audit | `ruff` incl. `flake8-bandit` security rules, `hadolint`, pre-commit hooks |
| Supply chain | Trivy (deps + image), SPDX SBOM, cosign keyless signature, SLSA provenance |
| Containers | Multi-stage build, non-root fixed UID, OpenShift-compatible, OCI labels |
| Observability | Prometheus metrics labelled by route template, OTLP traces, JSON logs with `trace_id` |
| Security | Least-privilege `permissions:` per job, actions pinned by SHA, no long-lived registry or signing keys |

## Quick start

```bash
make install test lint        # local checks
docker compose up --build      # API on :8080, Jaeger on :16686
curl -X POST localhost:8080/api/v1/items \
     -H 'content-type: application/json' \
     -d '{"name":"widget","quantity":3,"price_cents":250}'
curl localhost:8080/metrics | grep http_server
```

## Design decisions

**Scan before push, not after.** The image is built with `load: true`, scanned, and only then
pushed. The alternative (push, then scan in the registry) is common, but it means a vulnerable
image is already pullable for a while. The second build is almost free because of the GHA layer
cache.

**Keyless signing instead of a cosign key pair.** A stored private key is one more long-lived
secret that has to be rotated and protected. With keyless signing the workflow's OIDC token
proves *which repository and workflow* produced the image; the signature is bound to that
identity and recorded in the Rekor transparency log. The trade-off: verification depends on
the public Sigstore infrastructure. In an air-gapped environment a KMS-backed key would be
the better choice.

**Metrics labelled by route template.** `/api/v1/items/{item_id}` instead of the raw path.
Raw paths with IDs create one time series per item and eventually overload Prometheus. Unknown
routes are collapsed into `route="unmatched"`. A test guards this behaviour.

**Liveness ≠ readiness.** `/healthz` never checks dependencies; otherwise a database outage
would make Kubernetes restart every pod, which turns a partial outage into a full one.
`/readyz` is the place for dependency checks.

**Tracing is opt-in via environment.** No collector is needed for tests or local runs; the
standard `OTEL_*` variables configure the exporter in the cluster.

**`python:3.13-slim` rather than distroless.** Distroless would reduce the attack surface
further, but its Python images lag behind CPython releases and contain no shell for
debugging. With `ignore-unfixed` scanning, slim currently gives a clean report. Revisit if the
scan starts failing on base-image CVEs.

## Limitations

- Storage is in memory and per process, so multiple replicas do not share data. A real service
  would use PostgreSQL (CloudNativePG in the cluster or Azure Database for PostgreSQL).
- Third-party actions are pinned by commit SHA (a moved tag cannot change what runs);
  Dependabot proposes updates. Major-version upgrades of actions are reviewed manually.
- No integration tests against a running container yet (next step: `testcontainers` or a
  smoke test job that runs the built image).

## Repository settings required

| Setting | Purpose |
|---|---|
| `vars.GITOPS_REPO` | e.g. `your-user/gitops-kubernetes-platform` – enables the promotion hand-off |
| `secrets.GITOPS_DISPATCH_TOKEN` | fine-grained token limited to that repository, *Contents: read & write* |

Without these the pipeline still builds, scans, signs and publishes; it just skips the hand-off.
