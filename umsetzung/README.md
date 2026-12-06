# STT Service

Lokaler Transkriptionsdienst mit Datei-Jobs, Sprecherprofilen und WebSocket-Streaming. Die [Anforderungen](../anforderungen/README.md) liegen getrennt davon.

[Architekturvorschlag und Produktauswahl](architekturentscheidung.md)

[STT-Testreihe für deutschsprachige Aufnahmen](asr-benchmark.md)

## Phase 1 starten

Der Compose-Dienst verwendet **WhisperX (`large-v3`) für Text und Zeitmarken** und **Nemotron 3 für die Sprechertrennung**. Standardmäßig läuft alles auf der CPU, Whisper in `int8`. Die GPU-Variante nutzt CUDA und Whisper in `float16` und benötigt das NVIDIA Container Toolkit. Beide Varianten nutzen dasselbe Container-Image und dieselben lokalen Modellgewichte; beim CPU-Start wird keine GPU durchgereicht. Modelle einmalig beschaffen und Image bauen (Internet für die erstmalige Bereitstellung, nicht für den Betrieb):

```bash
mkdir -p umsetzung/modelle
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose -f umsetzung/docker-compose.yml run --rm modelle
docker compose -f umsetzung/docker-compose.yml up -d --build
```

**Mit NVIDIA-GPU** stattdessen starten (auch zum Umschalten einer bestehenden Instanz):

```bash
docker compose -f umsetzung/docker-compose.yml -f umsetzung/compose.gpu.yml up -d --build
```

Zum Zurückschalten auf CPU wieder nur die Hauptdatei verwenden. Port, API und Datenvolumes bleiben gleich; dabei wird der Analysecontainer neu gestartet.

**Aufbewahrung:** Abgeschlossene Datei-Jobs mit Transkripten werden nach fünf Tagen automatisch gelöscht. Die zur Analyse dekodierte Arbeitskopie wird bereits am Jobende entfernt. Gespeicherte Stimmproben liegen im separaten Profilvolume und verfallen nicht automatisch. Dateikopien in anderen Anwendungen wie OWI sind davon nicht betroffen.

Für eine frische Installation benötigt der Modell-Setup-Job Zugriff auf das WeSpeaker-Embedding von pyannote Community-1. Akzeptiere die Bedingungen auf Hugging Face und übergib einen Lesetoken aus der Shell mit `run --rm -e HF_TOKEN modelle`. Die [Beispielkonfiguration](.env.example) enthält keine Schlüssel. Für einen anderen Port `SPEAKER_API_PORT` exportieren oder Compose explizit mit `--env-file umsetzung/.env` starten.

Das API-Gateway lauscht standardmäßig auf `0.0.0.0:9010`. Ohne `STT_API_TOKEN` bleibt die Authentifizierung für lokale Entwicklung deaktiviert; mit gesetztem Wert benötigen alle HTTP-Routen außer `/health` den Header `Authorization: Bearer …`. Auch WebSocket-Clients müssen diesen Header beim Handshake senden. Mit `SPEAKER_API_BIND=127.0.0.1` bleibt der Host-Port lokal; `SPEAKER_API_PORT` ändert ihn. Die Analyse läuft in einem internen Netz, lädt Modelle aus `umsetzung/modelle/` und erhält keinen Hugging-Face-Token. Vorbereitet sind Wortzeitmarken für Deutsch und Englisch. Für den Pilot gelten die nativen WhisperX-Routen:

```bash
curl -fsS http://127.0.0.1:9010/health
curl -fsS -F 'audio_file=@aufnahme.wav' 'http://127.0.0.1:9010/jobs?language=de'
curl -fsS http://127.0.0.1:9010/jobs/JOB_ID
curl -fsS http://127.0.0.1:9010/jobs/JOB_ID/result
```

## CPU-Produktion mit Traefik

`compose.prod.yml` startet die API ohne Host-Port unter `diarization-service.ki.cyberamt.de`. Traefik und API-Gateway teilen `stt-frontend`; nur Gateway und Analyse teilen das interne Netz `stt-backend`. Der Analysecontainer bleibt dadurch von Traefik und der UI getrennt. Das externe Netz einmalig anlegen und auch den Traefik-Container damit verbinden:

```bash
docker network create stt-frontend
docker network connect stt-frontend traefik  # nur falls Traefik noch nicht Mitglied ist
```

In `umsetzung/.env` mindestens einen zufälligen Token setzen:

```dotenv
STT_API_TOKEN=<Ausgabe von: openssl rand -hex 32>
STT_CPUS=8
STT_MEMORY_LIMIT=28g
STT_MEMORY_RESERVATION=12g
OMP_NUM_THREADS=8
```

Dann ohne GPU-Override starten:

```bash
docker compose --env-file umsetzung/.env \
  -f umsetzung/docker-compose.yml -f umsetzung/compose.prod.yml up -d --build
curl -fsS https://diarization-service.ki.cyberamt.de/health
curl -fsS -H "Authorization: Bearer $STT_API_TOKEN" \
  https://diarization-service.ki.cyberamt.de/v1/speakers
```

Der Produktions-Override verlangt den Token, setzt CPU/INT8, begrenzt den Analysecontainer standardmäßig auf acht CPUs und 28 GiB RAM und veröffentlicht keinen unverschlüsselten Host-Port. `/health` bleibt absichtlich ohne Token für Docker und Traefik erreichbar.

Der Jobstatus lautet bei erfolgreichem Abschluss `done`. Sprecherlabels sind anonym. Der Pilot liefert den nativen WhisperX-Output; eine separate Überlappungsspur und die eigenen `/v1/transcription-jobs`-Routen sind noch nicht Teil dieses Compose-Dienstes.

`diarization.model` nennt das verwendete Modell. Nemotron erkennt bis zu acht Sprecher selbstständig; Parameter für die Sprecherzahl sind bei diesem Backend Prüfgrenzen und erzwingen keine Aufteilung. `hotwords` und `initial_prompt` bleiben für WhisperX verfügbar. Sprecherprofil-Embeddings sind nicht Teil dieser Phase.

**CPU-Einzeltest:** Nemotron 3 trennte bei `Meeting.mp3` ohne GPU und ohne Netzwerk dieselben drei Sprecherlabels wie auf der GPU: 156 Sprecherabschnitte in 3,4 Sekunden Modelllaufzeit (acht CPU-Threads, nach Modellladung). Das misst nur die Sprechertrennung, nicht die Laufzeit der vollständigen Pipeline.

**CPU-Streaming:** Die vollständige Compose-Pipeline lief ohne sichtbares CUDA auf einem Intel Core Ultra 7 265K. Ein einzelner 180-s-Echtzeitstream (`Meeting.mp3`, 6-s-Blöcke, keine parallelen Datei-Jobs) lieferte 52 Textsegmente und drei anonyme Sprecherlabels; ein Segment blieb unzugeordnet. Erster Text nach 11,0 s, Abschluss 3,9 s nach dem letzten Audiopaket. Die mediane Verzögerung nach Blockende lag je Minute bei 4,49 / 4,36 / 4,18 s. In diesem Test wuchs der Rückstand nicht. Die tatsächliche Latenz hängt von der CPU und der Auslastung ab.

## Phase 2: Lokale Sprecherprofile (Pilot)

Der Modell-Setup-Job lädt das WeSpeaker-Embedding aus Community-1 nach, falls es nicht bereits lokal liegt. Nur dafür bei Bedarf `docker compose … run --rm -e HF_TOKEN modelle` verwenden. Der Analysecontainer braucht kein Token. Stimmabgleich läuft auf der CPU; die Diarisierung bleibt Nemotron 3.

```bash
base=http://127.0.0.1:9010
curl -fsS -H 'Content-Type: application/json' -d '{"display_name":"Testperson"}' "$base/v1/speakers"
curl -fsS -F 'file=@aufnahme.wav' -F 'start=24' -F 'duration=4' -F 'confirmed=true' \
  "$base/v1/speakers/PERSON_ID/samples"
curl -fsS -F 'audio_file=@aufnahme.wav' "$base/jobs?language=de&match_speakers=true"
curl -fsS "$base/jobs/JOB_ID/speaker-matches"
curl -fsS -X PUT -H 'Content-Type: application/json' -d '{"person_id":"PERSON_ID"}' \
  "$base/jobs/JOB_ID/speakers/SPEAKER_01"
```

Beim Job-Upload begrenzen `match_start` und `match_end` (Sekunden ab Aufnahmebeginn, 2–60 s Abstand) optional den Profilabgleich, z. B. `?language=de&match_speakers=true&match_start=30&match_end=50`. Die Sprechertrennung und das Transkript laufen weiterhin über die vollständige Aufnahme. Die Vorschläge werden nur aus Sprecherabschnitten im Suchintervall berechnet.

Proben sind manuell freizugebende, überlappungsfreie Ausschnitte (2–12 s, höchstens 20 pro Profil). Profile und Proben können über `GET` auf den Listenrouten und `DELETE` auf ihrer ID verwaltet werden. Das Ergebnis enthält höchstens drei **unbestätigte** Profilvorschläge pro Label; Ähnlichkeitswerte sind keine Wahrscheinlichkeiten. Labels werden nie automatisch umbenannt und eine Bestätigung registriert keine Probe. Jobs ohne ausdrückliches `match_speakers=true` speichern keine Abgleichvektoren. Rohproben und Referenzvektoren liegen im lokalen Compose-Volume `profiles`; Job-Vektoren unterliegen dem Job-Ablauf. Der Pilot hat weder Benutzerauthentifizierung noch eigene Datenträgerverschlüsselung oder Mandantentrennung. Nur Testdaten bzw. freigegebene Proben verwenden; vor Mehrbenutzerbetrieb Zugriffsschutz und verschlüsselte Speicherung einrichten.

## Phase 3: Live-Pilot

`ws://127.0.0.1:9010/v1/transcription-streams/live?language=de&seconds=6`: Nach `stream.ready` fortlaufend binäre Frames mit 16-kHz-Mono-PCM (signed 16-bit little endian) senden, am Ende die Textnachricht `end`. Der Server sendet `segment.final`, danach `chunk.processed` und zum Session-Ende `stream.completed`. Nicht nach jedem gesendeten Block auf `chunk.processed` warten: Nemotron braucht etwas nachfolgendes Audio für die Sprecherzuordnung. Zeitmarken gelten ab Streambeginn. Eine Live-Session gleichzeitig; eine zweite erhält `busy`. **Im Stream gibt es anonyme Sprecherlabels, aber keinen Zugriff auf die Sprecherdatenbank und keine Namensvorschläge.** Nemotron hält seinen Sprecherzustand im Arbeitsspeicher für die Dauer der Verbindung. Der Pilot sendet noch keine vorläufigen Segmente und erstellt keinen Datei-Job.

**Live-Vorrang auf CPU und GPU:** Modellladen, Sprechertrennung und Transkription für den Stream kommen vor wartenden Datei- und Profilaufträgen. Innerhalb jeder Prioritätsstufe gilt die Eingangsreihenfolge. Bereits laufende Inferenz wird nicht unterbrochen und belegt ihren Platz auch dann bis zum Ende, wenn der Aufrufer abbricht. Bei einem dauerhaft ausgelasteten Stream können Datei-Jobs länger warten; es gibt keine garantierte maximale Wartezeit.

Der [Mischlasttest](tools/mixed_latency.py) misst einen 30-s-Stream allein und anschließend mit fünf gleichzeitigen Uploads (je 12 s Audio, gestartet bei Sekunde 4). Er erwartet das Compose-Standardlimit von vier Datei-Jobs. Nur gegen eine Testinstanz ausführen: Der Test legt Datei-Jobs an.

**CPU-Messung mit vier angenommenen Datei-Jobs:** Vorher kam der erste Text nach 24,94 s, mit Vorrang nach 25,30 s. Der Median nach Blockende lag bei 14,50 bzw. 14,97 s. In diesem Szenario brachte der Vorrang also keinen messbaren Gewinn. Alle vier Jobs wurden fertig; der fünfte Upload erhielt HTTP 503, ein zweiter Stream `busy`.

```bash
ffmpeg -i Meeting.mp3 -t 30 -ar 16000 -ac 1 -f s16le input.pcm
python3 umsetzung/tools/mixed_latency.py input.pcm messwerte.json --base http://127.0.0.1:9012
```

Beispieltest (Host mit FFmpeg und Python-Paket `websockets`):

```bash
python3 umsetzung/tools/live_test.py Meeting.mp3
```

Die blockweise Verarbeitung liefert bereits während der Aufnahme Ergebnisse, kann aber Wörter an Blockgrenzen abschneiden oder Sprecherlabels aufteilen. Als `null` ausgegebene Labels sind nicht sicher zuzuordnen. Für verbindliche Ergebnisse den Datei-Job verwenden.

**Pilotbefund auf der RTX 5070 Ti:** Die ersten 180 Sekunden von `Meeting.mp3` ergaben im zustandsbehafteten Echtzeittest drei Labels und 1 von 51 Textsegmenten ohne Zuordnung. Der frühere blockweise Ansatz ergab vier Labels und 13 von 49 Segmenten ohne Zuordnung. Die mediane Verzögerung nach Blockende betrug pro Minute 1,44 / 1,45 / 1,43 s, ohne wachsenden Rückstand. Gemessen mit warmen Modellen und ohne parallele Datei-Jobs; die inhaltliche Sprecherzuordnung ist nicht manuell geprüft. Für die Profil-API wurden Anlegen, Proben-Upload, Top-3-Ausgabe, manuelle Zuordnung und Profil-Löschung mit temporären Testprofilen geprüft; das ist kein Nachweis der Namenserkennung.

### Blockgröße und Sprecherkonsistenz

Auf denselben 180 Sekunden von `Meeting.mp3`:

| Modus | Erster Text | Größter Versatz ab Textsegmentende | Labels | Zeitliche Übereinstimmung mit Dateilauf |
|---|---:|---:|---:|---:|
| Alte blockweise Sprecherzuordnung, 6 s | 6,64 s | 6,46 s | 4 | 49,92 % |
| Nemotron mit Sprecherzustand, 6 s | 7,70 s | 7,40 s | 3 | 97,70 % |
| Nemotron mit Sprecherzustand, 3 s | 4,51 s | 3,79 s | 3 | 97,86 % |

Mit 3-Sekunden-Blöcken lag der Median nach Blockende in allen drei Minuten bei rund 1,3 Sekunden, ohne wachsenden Rückstand. `seconds=3` ist für niedrige Latenz bereits nutzbar. Standard bleibt 6 Sekunden, bis auch die **Textqualität** mit kürzeren Blöcken geprüft ist.

[`live_speaker_compare.py`](tools/live_speaker_compare.py) vergleicht gespeicherte Stream-Ereignisse mit einer Datei-Diarisierung (`[start, end, label]` je Zeile in einer JSON-Liste). Es ordnet Labels eins zu eins zu und zählt nur vergleichbare Zeit mit genau einem Referenz- und einem Live-Label. Fehlende, unklare und überlappende Zeit wird separat ausgewiesen. Die Prozentzahl ist ein **Vergleich mit dem Dateilauf**, keine Erkennungsgenauigkeit gegen manuell annotierte Sprecher.

## Tests

Die Unit-Tests sind vom Laufzeitcode und von den ressourcenintensiven Benchmarks getrennt:

```bash
python3 -m unittest discover -s umsetzung/tests -v
python3 -m unittest discover -s umsetzung/benchmarks/tests -v
```

Tests mit PyTorch, pyannote oder GPU-Abhängigkeiten im gebauten STT- bzw. Benchmark-Container ausführen. Modellgewichte, Aufnahmen und erzeugte Ergebnisse gehören nicht ins Repository.
