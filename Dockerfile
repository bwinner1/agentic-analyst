# The website as a container, for the public demo on Cloud Run (deploy/cloudrun/README.md).
# Local test:  docker build -t agentic-analyst . && docker run --rm -p 8080:8080 -e OPENROUTER_API_KEY \
#                  -e ANALYST_PUBLIC_DEMO=1 agentic-analyst
# On Linux the analysis sandbox brings its own kernel boundary (ANALYST_SANDBOX_ISOLATION=seccomp, the default): the
# generated code gets no network and cannot read the server's environment, so the container needs no egress rules.
# Docker's default seccomp profile allows the sandbox to install its filter; keep the CMD's exec (see below).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install -e ".[importer,app,analyst]"
COPY .streamlit ./.streamlit
COPY app ./app
COPY benchmarks/__init__.py benchmarks/generate_sensor_case.py ./benchmarks/
COPY demo ./demo

# The site and the analysis code it runs work as an unprivileged user that can write only the data folders.
# Cloud Run keeps them in memory: they start empty on every new instance.
RUN useradd --create-home --uid 10001 analyst \
    && mkdir uploads import_logs local_registry local_registry_imports local_registry_docs analysis_runs data \
    && chown analyst uploads import_logs local_registry local_registry_imports local_registry_docs analysis_runs data
USER analyst

EXPOSE 8080
# Cloud Run sends requests to $PORT and caps a request at 32 MiB, so uploads are capped just below that. exec makes
# Streamlit replace the shell, so no other process keeps the API key in a /proc environ the sandbox could read.
CMD ["sh", "-c", "exec streamlit run app/Home.py --server.address=0.0.0.0 --server.port=${PORT:-8080} --server.maxUploadSize=30"]
