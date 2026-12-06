# STT Service

Lokaler Transkriptionsdienst per Docker Compose: Datei-Jobs mit Zeitmarken und Sprecherlabels, optionale Sprecherprofile und WebSocket-Livestreaming ohne Datenbankabgleich.

- [Installation, Konfiguration und API-Beispiele](umsetzung/README.md)
- [Beispielkonfiguration ohne Zugangsdaten](umsetzung/.env.example)
- [Anforderungen und Roadmap](anforderungen/README.md)
- [Drittkomponenten und Modelllizenzen](umsetzung/NOTICE.md)
- [Reproduzierbare ASR-Benchmarks](umsetzung/benchmarks/README.md)

## Verzeichnisstruktur

| Pfad | Inhalt |
|---|---|
| `umsetzung/service/` | Code und Image für den laufenden API-Dienst |
| `umsetzung/tools/` | Manuelle Last-, Live- und Vergleichswerkzeuge |
| `umsetzung/tests/` | Schnelle Unit-Tests des Dienstes |
| `umsetzung/benchmarks/` | Isolierte Modellvergleiche, Scoring und Benchmark-Tests |
| `docs/` | Architektur- und Fachkonzept |

Die markierte Version **v0.1.0** bleibt der ursprüngliche lokale Pilot. Neuere Änderungen werden über die Commit-Historie nachvollzogen. Das API-Gateway bindet standardmäßig an `0.0.0.0`; für lokalen Betrieb kann die Bearer-Authentifizierung deaktiviert bleiben. Der Traefik-Produktions-Override verlangt `STT_API_TOKEN`, entfernt den Host-Port und trennt `stt-frontend` vom internen Netz `stt-backend`. Für reinen Loopback-Betrieb `SPEAKER_API_BIND=127.0.0.1` setzen.
