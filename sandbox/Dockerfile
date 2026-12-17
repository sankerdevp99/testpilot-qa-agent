# Locked-down image the generated tests run in (DockerSandbox).
# Build:  docker build -t testpilot-sandbox:latest sandbox/
# Run by DockerSandbox with: --network none --read-only --memory 512m --cpus 1 --pids-limit 128
FROM python:3.12-slim
RUN pip install --no-cache-dir "pytest>=8" "coverage>=7" \
 && useradd --create-home --uid 1000 runner
USER runner
WORKDIR /work
