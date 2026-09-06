FROM python:3.11-slim

# Install system dependencies if needed (e.g. for building extensions)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install uv for fast dependency management
RUN pip install uv

WORKDIR /app

# Copy the project dependency definitions
COPY pyproject.toml ./

# Install dependencies into the system environment
RUN uv pip install --system -e .

# Copy the rest of the application
COPY . .

EXPOSE 8000

# Start the application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
