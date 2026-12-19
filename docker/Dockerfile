FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates ffmpeg inotify-tools mkvtoolnix libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY src/requirements.txt .
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt
ENV MODEL_DIR=/models DATA_DIR=/data PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY src/tagger/ ./tagger/
COPY src/tag_music.py src/train_custom_genres.py src/entrypoint.py ./
COPY config/genre_map.example.json LICENSE ./
ENTRYPOINT ["python", "/app/entrypoint.py"]
CMD ["scan"]
