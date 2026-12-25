FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Saigon

RUN apt-get update && apt-get install -y --no-install-recommends \
        chromium \
        xvfb \
        x11vnc \
        novnc \
        websockify \
        python3 \
        python3-pip \
        ca-certificates \
        fonts-noto-core \
        tzdata \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --no-cache-dir --break-system-packages \
        yt-dlp \
        aiohttp \
        websockets

WORKDIR /app
COPY app ./app

CMD ["python3", "-m", "app.main"]
