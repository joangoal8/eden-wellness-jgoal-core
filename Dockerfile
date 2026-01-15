# Use Python 3.11 slim image
FROM python:3.11-slim

# Set working directory
WORKDIR /core

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/core

# Install system dependencies
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        g++ \
        libxml2-dev \
        libxslt-dev \
        libffi-dev \
        libssl-dev \
        curl \
        && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy application code (excluding files listed in .dockerignore)
COPY . .

# Create non-root user for security
RUN useradd --create-home --shell /bin/bash core

# Create config directory and ensure service account file is accessible
RUN mkdir -p /core/config && \
    if [ -f core/config/firebase_admin_auth.json ]; then \
        cp core/config/firebase_admin_auth.json /core/config/ && \
        chown core:core /core/config/firebase_admin_auth.json; \
    fi && \
    if [ -f core/config/goalytics-service-account.json ]; then \
        cp core/config/goalytics-service-account.json /core/config/ && \
        chown core:core /core/config/goalytics-service-account.json; \
    fi

# Set proper ownership (excluding large directories that shouldn't exist)
RUN chown -R core:core /core \
    && find /core -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true \
    && find /core -name "*.pyc" -delete 2>/dev/null || true

USER core

# Expose port
EXPOSE 8080

# Health check
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8080/ || exit 1

# Run the application
CMD ["uvicorn", "core.main:app", "--host", "0.0.0.0", "--port", "8080"]