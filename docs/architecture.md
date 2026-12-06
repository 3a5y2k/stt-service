# Architektur

## Komponenten

| Komponente | Aufgabe |
|---|---|
| `gateway` | Nginx-Upload- und WebSocket-Gateway auf internem Port 9000 |
| `backend` | WhisperX, Nemotron, WeSpeaker, Job-Queue und Profilverwaltung |
| `ui` | Login, Jobbesitz, Vorschauen, Korrekturen und Administration |
| `model-download` | einmaliger, expliziter Download in `models/` |

## Modelle

- **Transkription:** WhisperX mit Whisper `large-v3`, CPU `int8` oder GPU `float16`.
- **Sprechertrennung:** NVIDIA Nemotron 3 Diarization, lokal geladen.
- **Stimmabgleich:** WeSpeaker-Embedding aus pyannote Community-1; Stimmprofile bleiben getrennt von Jobdaten.
- **ASR-Alternative:** Parakeet INT8 war im Benchmark der beste CPU-Kandidat, ist aber noch nicht das Produktionsbackend.

## Netze

```text
Client ─ veröffentlichte Host-Ports ─┬─ gateway ─ internes Backend-Netz ─ backend
                                    └─ ui
```

Die UI spricht über den Alias `diarization-api` mit dem Gateway und kennt das Backend-Netz nicht. Nur das Gateway verbindet Frontend und Backend. Compose erzeugt ein gemeinsames Frontend-Netz für Gateway und UI sowie ein internes Backend-Netz für Gateway und Inferenzdienst. Ein externer Reverse Proxy ist optional und nicht Bestandteil der Standardkonfiguration.

## Daten

| Speicher | Inhalt | Standardaufbewahrung |
|---|---|---:|
| `jobs` | Jobstatus und Transkripte | 5 Tage nach Abschluss |
| `profiles` | Personen, Embeddings und bestätigte Rohproben | bis zur manuellen Löschung |
| `ui-data` | Jobbesitz, Korrekturen und MP3-Vorschauen | Vorschauen/Korrekturen 5 Tage |
| `models/` | lokale Modellgewichte | administrativ |

Der Backend-Container hat im Betrieb kein externes Netz. Downloads erfolgen ausschließlich über den profilierten Setup-Container.
