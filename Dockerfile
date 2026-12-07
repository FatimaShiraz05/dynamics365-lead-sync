# Small image that runs the lead sync. Settings come from environment variables at run time (never baked in).
FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Security fixes for the Debian packages in the base image (found by the Trivy scan), then the one dependency.
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir "requests>=2.31" && useradd --create-home --uid 10001 leadsync
COPY leadsync/ leadsync/
USER leadsync
ENTRYPOINT ["python", "-m", "leadsync.sync"]
CMD ["--help"]

# Test stage: same code plus pytest, the fake Dataverse API and the demo. Building it runs the tests.
FROM app AS test
USER root
RUN pip install --no-cache-dir "pytest>=8"
COPY pytest.ini mock_dataverse.py run_demo.py ./
COPY tests/ tests/
COPY k8s/test/ k8s/test/
COPY sample/ sample/
RUN mkdir output && chown leadsync output
USER leadsync
RUN python -m pytest -q
