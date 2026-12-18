FROM node:24-bookworm-slim AS frontend
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit
COPY next.config.ts tsconfig.json postcss.config.mjs ./
COPY app ./app
ENV FINFORENSICS_RELEASE_MODE=competition-hosted NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.13-slim-bookworm AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends nginx-light ca-certificates libseccomp2 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 10001 competition && useradd -M -u 10001 -g 10001 competition \
    && install -d -m 0700 -o 10001 -g 10001 /run/finforensics
WORKDIR /opt/finforensics
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY scripts/competition_hosted.py scripts/competition_image.py scripts/competition-nginx.conf ./scripts/
COPY --from=frontend /src/out ./site
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FINFORENSICS_RELEASE_MODE=competition-hosted
USER 10001:10001
ENTRYPOINT ["python", "-m", "scripts.competition_image"]
