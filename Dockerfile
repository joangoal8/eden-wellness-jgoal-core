# Use Python 3.11 slim image
FROM python:3.11-slim

# Set working directory
WORKDIR /core

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/core

# curl for the HEALTHCHECK; every Python dependency installs from a wheel
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy application code (excluding files listed in .dockerignore: no .env, no service account keys).
# On Cloud Run, Firebase Admin uses the service's own identity (Application Default Credentials)
COPY . .

# Create non-root user for security
RUN useradd --create-home --shell /bin/bash core \
    && chown -R core:core /core

USER core

# Expose port
EXPOSE 8080

# Metadata labels for traceability
LABEL org.opencontainers.image.source="https://github.com/joangoal8/eden-wellness-jgoal-core"
LABEL org.opencontainers.image.description="Eden Core — wellness plans, content and coach API"

# Health check
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/health || exit 1

# Run the application.
# --proxy-headers + --forwarded-allow-ips="*" make uvicorn trust Cloud Run's X-Forwarded-Proto, so generated
# URLs use https. "*" is safe because the container only receives traffic through Cloud Run's front end
CMD ["uvicorn", "core.main:app", "--host", "0.0.0.0", "--port", "8080", "--timeout-keep-alive", "1800", "--proxy-headers", "--forwarded-allow-ips", "*"]
