# API

## Authentifizierung

Wenn `STT_API_TOKEN` gesetzt ist, gilt für alle HTTP-Routen außer `/health`:

```http
Authorization: Bearer <token>
```

WebSocket-Clients senden denselben Header beim Handshake. Ungültige HTTP-Anfragen erhalten `401`, WebSockets werden mit Policy-Verstoß geschlossen.

## Datei-Jobs

| Route | Funktion |
|---|---|
| `POST /jobs` | Datei annehmen; Parameter unter anderem `language`, `hotwords`, `match_speakers`, `match_start`, `match_end` |
| `GET /jobs/{id}` | Status und Fortschritt |
| `GET /jobs/{id}/result` | Transkript mit Segmenten und Wortzeitmarken |
| `GET /jobs/{id}/speaker-turns` | nicht-exklusive Sprecherintervalle |
| `GET /jobs/{id}/speaker-matches` | Profilkandidaten je Sprecherlabel |
| `POST /jobs/{id}/speaker-matches/interval` | erneuter Abgleich eines Zeitbereichs |
| `PUT /jobs/{id}/speakers/{label}` | manuelle Profilzuordnung |

Uploads sind auf 500 MiB und zwei Stunden Audio begrenzt. Maximal vier Datei-Jobs werden gleichzeitig angenommen. Abgeschlossene Ergebnisse verfallen standardmäßig nach fünf Tagen.

## Profile und Proben

| Route | Funktion |
|---|---|
| `GET/POST /v1/speakers` | Profile auflisten/anlegen |
| `DELETE /v1/speakers/{id}` | Profil mit Proben löschen |
| `GET/POST /v1/speakers/{id}/samples` | Proben auflisten/speichern |
| `PUT/DELETE /v1/speakers/{id}/samples/{sample}` | Probe ersetzen/löschen |
| `GET /v1/speakers/{id}/samples/{sample}/audio` | gespeicherte Probe anhören |
| `POST /v1/speaker-matches` | einzelner Ausschnitt, höchstens 10 Sekunden |
| `POST /v1/speaker-matches/interval` | mehrere Sprecher in 2–60 Sekunden suchen |

Eine Probe erfordert `confirmed=true`, dauert 2–12 Sekunden und wird vor dem Speichern auf ausreichend Sprache sowie weitere Stimmen geprüft. Vorschläge verändern keine Zuordnung.

## Live-Streaming

`/v1/transcription-streams/live?language=de&seconds=3` akzeptiert binäres PCM S16LE, 16 kHz, mono. Nach `stream.ready` sendet der Client fortlaufend Blöcke und abschließend die Textnachricht `end`. Antworten: `segment.final`, `chunk.processed`, `stream.completed` oder `stream.error`. Eine Live-Session gleichzeitig; Profilmatching ist im Stream nicht aktiv.
