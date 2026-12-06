# syntax=docker/dockerfile:1
FROM python:3.11-slim

# CJK TrueType for PDF embedding + poppler for PNG preview and font audit.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        fonts-arphic-gbsn00lp \
        fonts-noto-cjk \
        poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt

COPY . /app

# Pin the font that has full CJK + Latin + arrow coverage, so SVG and PDF share metrics.
ENV ARM_FONT=/usr/share/fonts/truetype/arphic-gbsn00lp/gbsn00lp.ttf
ENV PYTHONUNBUFFERED=1
ENV MPLBACKEND=Agg

WORKDIR /app
ENTRYPOINT ["python", "src/reproduce.py"]
CMD ["--input", "/input", "--output", "/app/output"]
