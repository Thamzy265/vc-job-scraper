# Pinned to a patch version and to the multi-arch index digest (so amd64 and arm64 both work).
# Dependabot proposes newer patch versions and updates the digest.
FROM python:3.12.16-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Runtime dependencies only (pytest stays out of the image), pinned and checked against hashes,
# and wheels only, so pip never builds a package (that would pull in unhashed build tools).
COPY requirements-lock.txt ./
RUN pip install --only-binary=:all: --require-hashes -r requirements-lock.txt

COPY LICENSE scraper.py config.yaml companies.yaml ./

# Run as a normal user, not root. Reports land in /app/output, "seen" history in /app/state.
# Mount both so they survive between runs. The scraper checks at start that both are writable.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/output /app/state \
    && chown app:app /app/output /app/state
VOLUME ["/app/output", "/app/state"]
USER app

ENTRYPOINT ["python", "scraper.py"]
