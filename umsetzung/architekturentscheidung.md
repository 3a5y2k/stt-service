# Umsetzungsempfehlung: Open-Source-Engine, kleine eigene API

**Vorschlag, noch nicht im Labor erprobt.** Die Audioverarbeitung nicht selbst entwickeln. Für den ersten Pilot den [WhisperX ASR Service](https://github.com/murtaza-nasir/whisperx-asr-service) mit lokalem WhisperX und [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) einsetzen. Der Dienst bringt Upload, Hintergrund-Jobs, Status und separaten Ergebnisabruf mit. Nicht sofort forken: Erst die native API testen und nur dann eine dünne FastAPI-Fassade bauen, wenn der vereinbarte API-Vertrag oder die Zugriffskontrolle das erfordern.

Community-1 ist die Integrations-Baseline, nicht die endgültige Qualitätswahl. [Veröffentlichte Deutsch- und Englisch-Vergleiche](diarisierung-benchmark.md) sprechen dafür, Nemotron 3 nach Lizenzprüfung auf den gleichen Laboraufnahmen gegenzutesten.

| Baustein | Einsatz |
|---|---|
| WhisperX ASR Service (MIT) | Interner Inferenzdienst für Phase 1. Native Routen `/jobs`, `/jobs/{id}` und `/jobs/{id}/result`. Alpha, keine eingebaute Authentifizierung. Nur intern erreichbar machen; Restart-Verhalten und Job-Aufbewahrung prüfen. |
| Eigene API-Fassade | Bei Bedarf Routen und Ergebnisformat vereinheitlichen, Job-Eigentümer und Bearer-Tokens prüfen. Das Backend bleibt austauschbar. Falls laufende Jobs einen Neustart überstehen müssen, eine persistente Queue mit Wiederanlauf einplanen statt sich auf das vorgeschlagene Backend zu verlassen. |
| [Speakr](https://github.com/murtaza-nasir/speakr) (AGPL-3.0) | Alternative, wenn Upload-Oberfläche, Transkripteditor und Benutzerverwaltung als fertige Anwendung gewünscht sind. Für Phase 2 als Referenz bzw. zur Wiederverwendung evaluieren. Explizite Freigabe einzelner Referenzproben und drei Kandidaten ohne automatische Zuordnung nicht als bereits abgedeckt voraussetzen. |

## Reihenfolge

1. **Datei-API:** Versionen und Modellartefakte fixieren. Ein deutsches Gespräch mit mindestens drei Personen als MP3, WAV und MP4 durch denselben Dienst schicken. Zeitmarken, Sprecherwechsel, wiederkehrende Sprecher, Überlappungen und Fehlerfälle prüfen. Danach den Offline-Start mit vorab importierten Modellen und gesperrtem Internet testen. Liefert das Backend die geforderten Überlappungsdaten nicht, zuerst prüfen, ob der Worker die nicht-exklusive Diarisierung von pyannote separat ausgeben kann; ein API-Adapter kann fehlende Daten nicht rekonstruieren.
2. **Sprecherdatenbank:** Separate lokale Profilverwaltung ergänzen, sofern Speakr den gewünschten Workflow nicht abdeckt. Manuelle Zuordnung, explizite Probenfreigabe und bis zu drei unterschiedliche Kandidaten mit Ähnlichkeitswerten sind Produktlogik; für Stimmmerkmale bestehende Embedding-Modelle nutzen. Keine automatische Namenszuweisung.
3. **Streaming:** Als separaten Worker entwickeln und [WhisperLiveKit](https://github.com/QuentinFuxa/WhisperLiveKit) für lokale Live-Transkription mit Diarisierung erproben. Backend- und Modelllizenzen der gewählten Konfiguration einzeln prüfen. Die Datei-API dabei unverändert lassen.

Den vorhandenen Labor-Whisper nicht zum Standardbackend machen: Der Live-Test lieferte zwar Text, aber keine Wort- oder Segmentzeitmarken. Lokales WhisperX bietet für die Sprecherzuordnung den passenderen Ausgangspunkt.

## Phase 1: Speicherbudget auf der RTX 5070 Ti

`nvidia-smi` meldete auf diesem Host 16.303 MiB gesamt und zum Messzeitpunkt 15.004 MiB frei. Die Planungsgrenze bleibt rund 14 GiB; für Desktop und andere Prozesse soll zusätzlich Reserve bleiben. Ziel für den Pilot sind **höchstens etwa 12 GiB zusätzlicher GPU-Speicher unter Last**, zu messen statt vorauszusetzen.

- Die Blackwell-Image-Variante verwenden und einen einzelnen GPU-Worker mit maximal einem aktiven Inferenzjob starten. Weitere Jobs gehen in die Warteschlange; kein Multi-GPU-Modus für den Pilot.
- Mit Whisper `large-v3`, `float16` und einer kleinen Batch-Größe (z. B. 4) beginnen. Den VRAM-Spitzenwert für Transkription, Wort-Alignment und Diarisierung gemeinsam bei einer längeren Datei messen, auch bei wiederholten Jobs. Keine Speicherangabe anderer GPUs als Nachweis übernehmen.
- Bei zu hoher Spitze zuerst die Batch-Größe senken, dann `int8_float16` für Whisper erproben und die deutsche Transkriptqualität erneut prüfen. Diarisierung auf CPU ist eine weitere Option, falls die verwendete Konfiguration das getrennt unterstützt; dann die Laufzeit mitmessen.
- Streaming und Datei-Jobs in Phase 3 nicht ohne eigenen Lasttest gleichzeitig auf derselben GPU ausführen.
