# 10. Packaging & Distribution Roadmap

For a deterministic command-line interface to be reliable in production, its distribution channel must be as secure and reproducible as its execution runtime. This section outlines the packaging and deployment strategies that form the miniConcierge distribution roadmap.

---

## 10.1 PyPI Packaging and Local Installation
[Provenance: I - Logical inference based on Python packaging standards]

The core miniConcierge CLI is packaged as a standard Python library distributable via PyPI or private artifact repositories (e.g., AWS CodeArtifact). The setup relies on a modern `pyproject.toml` configuration to specify dependencies and register the command-line entrypoint.

```toml
[project]
name = "mini-concierge-cli"
version = "3.0.0"
dependencies = [
    "typer>=0.9.0",
    "rich>=13.0.0",
    "pydantic>=2.0.0",
    "cryptography>=41.0.0"
]

[project.scripts]
mini-concierge-cli = "mini_concierge.commands:app"
```

This configuration ensures that running `pip install mini-concierge-cli` automatically exposes the `mini-concierge-cli` global executable, mapping it directly to the Typer application entrypoint.

---

## 10.2 Sandboxed Docker Containerization
[Provenance: I - Architectural design patterns for multi-tenant agents]

To eliminate the risk of privilege escalation and resource starvation during sandboxed execution (C2 gate), miniConcierge provides a Docker-based deployment model. 

```dockerfile
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y \
    git \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as non-privileged system user
RUN useradd -u 8888 appuser && chown -R appuser:appuser /app
USER appuser

ENTRYPOINT ["python", "-m", "mini_concierge.commands"]
```

By constraining the container's capabilities (e.g., running as a non-root user, limiting CPU and memory allocation via Docker cgroups), enterprise users can run arbitrary agent-generated code safely without exposing the host operating system.

---

## 10.3 CI/CD Automation for Prompt Packs
[Provenance: I - CI/CD pipeline automation patterns]

Prompt packs represent the active operational memory of the miniConcierge system. To ensure prompt packs undergo verification before production deployment, we define a GitHub Actions pipeline:

```yaml
name: Verify and Publish Prompt Pack

on:
  push:
    paths:
      - 'prompt_packs/**'

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout Code
        uses: actions/checkout@v3

      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'

      - name: Install CLI
        run: |
          pip install .

      - name: Validate Pack Signatures
        run: |
          mini-concierge-cli pack verify --pack-path prompt_packs/

      - name: Execute CLI Test Runs (C0-C4)
        run: |
          mini-concierge-cli execution sandbox --intent "run integration test suite"
```

This pipeline ensures that every prompt pack is cryptographically verified (confirming signatures against the public keys stored in the secure vault) and executes successfully in a sandbox before it is compiled and distributed to active worker pools.
