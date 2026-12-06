# Diarization Service

Lokale Transkription deutsch- und englischsprachiger Aufnahmen mit Wortzeitmarken, Sprechertrennung, freiwilligen Stimmprofilen und WebSocket-Streaming. API und STT Studio werden gemeinsam über Docker Compose betrieben; für die laufende Inferenz sind keine Cloud-Dienste erforderlich.

## Repository

| Pfad | Inhalt |
|---|---|
| `api/` | Backend-Erweiterungen, Authentifizierung und Container-Build |
| `ui/` | STT Studio mit Login, Jobverwaltung und Annotation |
| `benchmarks/` | isolierte ASR-Vergleiche und Scoring |
| `tests/` | schnelle API-Unit-Tests |
| `tools/` | Live-, Last- und Diagnosewerkzeuge |
| `docs/` | Anforderungen, Architektur, Betrieb, Sicherheit und Messergebnisse |
| `compose.yml` | lokaler CPU-Standard mit API und UI |
| `compose.gpu.yml` | optionale GPU-Erweiterung |
| `compose.prod.yml` | CPU-Produktion mit Token und Ressourcenlimits |

## Schnellstart

```bash
cp .env.example .env
mkdir -p models ui/secrets
python3 ui/users.py admin admin

HOST_UID=$(id -u) HOST_GID=$(id -g) \
  docker compose --profile setup run --rm -e HF_TOKEN model-download

docker compose up -d --build
```

- API: <http://127.0.0.1:9010>
- UI: <http://127.0.0.1:9011>

Für Produktion und Modellbeschaffung siehe [Betrieb](docs/operations.md) und [Produktionsbetrieb](docs/production.md).

## Dokumentation

- [Anforderungen und aktueller Status](docs/requirements.md)
- [Architektur](docs/architecture.md)
- [API](docs/api.md)
- [STT Studio](docs/ui.md)
- [Sicherheit und Datenschutz](docs/security.md)
- [Tests](docs/testing.md)
- [Benchmark-Ergebnisse](docs/benchmarks/asr.md)
- [Lizenzen](docs/licenses.md)
