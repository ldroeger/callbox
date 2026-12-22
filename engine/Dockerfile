FROM python:3.11-slim

WORKDIR /app

# sox spielt MP3/WAV/OGG einheitlich ab (inkl. Lautstärke und Mono-Mix);
# mpg123/aplay/ogg123 bleiben als Rückfall installiert.
RUN apt-get update && apt-get install -y --no-install-recommends \
        sox libsox-fmt-alsa libsox-fmt-mp3 libsox-fmt-base \
        mpg123 alsa-utils vorbis-tools \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pyserial==3.5

COPY call_engine.py .

CMD ["python", "-u", "call_engine.py"]
