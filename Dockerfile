FROM denoland/deno:bin-2.6.0 AS deno
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DENO_DIR=/tmp/deno \
    DATA_DIR=/data MEDIA_DIR=/media
COPY --from=deno /deno /usr/local/bin/deno
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home echobrain \
    && install -d -o echobrain -g echobrain /data /media
WORKDIR /app
COPY LICENSE README.md pyproject.toml ./
COPY src/ ./src/
ARG INSTALL_EMBEDDING=false
RUN if [ "$INSTALL_EMBEDDING" = true ]; then package='.[embedding]'; else package=.; fi \
    && pip install --no-cache-dir "$package" \
    && python -c "import nextcord.voice_client as v; assert v.has_dave" \
    && deno --version && ffmpeg -version && ffprobe -version
USER 10001:10001
CMD ["python", "-m", "echobrain"]
