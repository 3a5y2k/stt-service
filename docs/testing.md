# Tests

## Automatisierte Tests

```bash
python3 -m unittest discover -s tests/api -v
python3 -m unittest discover -s benchmarks/tests -v
docker compose config -q
STT_API_TOKEN=test docker compose -f compose.yml -f compose.prod.yml config -q
```

Tests für Profilfenster benötigen die Abhängigkeiten des Backend-Images und werden auf einem nackten Host übersprungen. Produktionsrelevant ist zusätzlich ein Container-Integrationstest: `/health` ohne Token muss `200`, eine Fachroute ohne/falsch `401` und mit korrektem Bearer-Token `200` liefern.

## Manuelle Werkzeuge

| Werkzeug | Zweck |
|---|---|
| `tools/live_test.py` | Datei als Echtzeit-PCM an den WebSocket senden |
| `tools/live_latency.py` | Block- und Abschlusslatenz erfassen |
| `tools/mixed_latency.py` | Live-Stream und parallele Datei-Jobs belasten |
| `tools/live_speaker_compare.py` | Live-Labels gegen Datei-Diarisierung vergleichen |

## Gemessene technische Befunde

- Nemotron 3 lief ohne Netzwerk und ohne Laufzeit-Hugging-Face-Token aus lokalen Gewichten.
- Auf einer 27,25-s-Syntheseprobe reservierte Nemotron etwa 416 MiB GPU-Speicher; Community-1 etwa 2.406 MiB. Das ist kein Qualitätstest.
- Auf 180 Sekunden Testaudio blieb die zustandsbehaftete GPU-Diarisierung über drei Minuten ohne wachsenden Rückstand; 3-s-Blöcke erreichten rund 1,3 s Median nach Blockende.
- Der CPU-Mischlasttest zeigte trotz Prioritätswarteschlange keine messbare Verbesserung der ersten Textausgabe. Priorisierung unterbricht keine bereits laufende Inferenz.

Qualitätsabnahmen müssen Roh-WER, cpWER, DER, Sprecherzählung und Stimmenmatching getrennt behandeln. Benchmark-Ergebnisse stehen unter [`docs/benchmarks`](benchmarks/).
