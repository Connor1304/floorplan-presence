# Standalone app, e.g. on Unraid or any Docker host.
#   docker build -t floorplan-presence .
#   docker run -p 8080:8080 -v floorplan-data:/data \
#     -e FP_HA_URL=http://homeassistant.local:8123 -e FP_HA_TOKEN=... floorplan-presence
FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .
ENV FP_DATA_DIR=/data FP_PORT=8080
VOLUME /data
EXPOSE 8080
CMD ["floorplan-presence"]
