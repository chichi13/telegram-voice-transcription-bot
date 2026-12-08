FROM python:3.11.9-slim-bullseye
LABEL maintainer="chichi13"

# /data keeps what must survive a new container: the downloaded Whisper model
# (several GB) and the list of authorized groups. Mount a volume on it.
ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/data \
    HF_HOME=/data/huggingface

WORKDIR /app

# Copy only requirements/ for caching purpose
COPY requirements/ requirements/

RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements/prod.txt

COPY . .

VOLUME /data

CMD ["python3", "main.py"]
