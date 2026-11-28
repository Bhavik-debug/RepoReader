FROM python:3.10-slim

WORKDIR /app

# Install system dependencies (needed for build-essential, git, etc.)
RUN apt-get update && apt-get install -y \
    build-essential \
    curl \
    git \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY . .

# Run the app on Hugging Face default port 7860. Inside a container the engine must listen on all
# interfaces: keep this port private to the backend's network and always set ENGINE_API_KEY.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "7860"]
