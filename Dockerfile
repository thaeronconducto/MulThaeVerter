FROM node:22-bookworm-slim AS frontend
WORKDIR /ui
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY vite.config.ts tsconfig.json ./
COPY web web
RUN npm run build

FROM python:3.12-slim-trixie AS engine
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 QT_QPA_PLATFORM=offscreen SAL_USE_VCLPLUGIN=gen
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg imagemagick libheif-plugin-x265 libheif-plugin-libde265 libraw-bin librsvg2-bin libreoffice-writer libreoffice-calc libreoffice-impress pandoc calibre ghostscript fonts-liberation fonts-dejavu-core tesseract-ocr ocrmypdf && rm -rf /var/lib/apt/lists/*
COPY --from=node:22-bookworm-slim /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd -m -u 10001 converter && mkdir -p /data && chown converter:converter /data
ENV MULT_DATA=/data
USER converter

FROM engine
COPY backend backend
COPY --from=frontend /ui/dist dist
CMD ["uvicorn","backend.api:app","--host","0.0.0.0","--port","8765"]
