FROM python:3.12-slim

# ffmpeg wajib untuk konversi ke MP3 (yt-dlp memanggilnya)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY server.py .
COPY public ./public
RUN mkdir -p data/songs && printf '[]' > data/library.json

ENV PORT=10000
EXPOSE 10000
CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:$PORT --timeout 900 --workers 1 --threads 4 server:app"]
