FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Prevent Python from writing .pyc files and enable unbuffered logging
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Install requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY . .

# Create the data directory for the SQLite database
RUN mkdir -p /app/data

# Expose /app/data as a persistent volume
VOLUME /app/data

# Expose port for cloudflared tunnel
EXPOSE 8080

# Start the application (FastAPI + Bot + Parser)
CMD ["python", "main.py"]
