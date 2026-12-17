# Runs the agent / benchmark itself. Generated tests still execute through the configured sandbox.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
# docker run -e GEMINI_API_KEY=... testpilot python -m testpilot.cli --out out
CMD ["python", "-m", "testpilot.cli", "--oracle-check"]
