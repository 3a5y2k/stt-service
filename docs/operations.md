# Betrieb

## Voraussetzungen

- Docker Engine mit aktuellem Compose-Plugin
- CPU-Betrieb: empfohlen 8 Threads und 24–28 GiB RAM
- GPU-Betrieb: NVIDIA Container Toolkit und ausreichend VRAM
- für den Erstbezug akzeptierte Hugging-Face-Bedingungen und ein Lesetoken

## Einrichtung

```bash
cp .env.example .env
mkdir -p models ui/secrets
python3 ui/users.py admin admin

HOST_UID=$(id -u) HOST_GID=$(id -g) \
  docker compose --profile setup run --rm -e HF_TOKEN model-download
```

Der Hugging-Face-Token wird nur an diesen einmaligen Container übergeben. Er gehört weder in das Image noch in die Laufzeitkonfiguration.

## CPU und GPU

CPU/INT8 ist der Standard:

```bash
docker compose up -d --build
```

GPU/FP16:

```bash
docker compose -f compose.yml -f compose.gpu.yml up -d --build
```

Healthcheck und Zugänge:

```bash
curl -fsS http://127.0.0.1:9010/health
# UI: http://127.0.0.1:9011
```

Bei gesetztem `STT_API_TOKEN` benötigen alle API-Aufrufe außer `/health` einen Bearer-Header. Die UI erhält den gleichen Token serverseitig aus der Compose-Umgebung.

## Wartung

- `jobs`, `profiles` und `ui-data` regelmäßig sichern; Profile getrennt und besonders geschützt behandeln.
- Vor Updates Backup/Restore und einen vollständigen Upload testen.
- Modellversionen nicht innerhalb bestehender Embedding-Profile mischen.
- Keine globalen Docker-Prunes als Betriebsroutine verwenden.
