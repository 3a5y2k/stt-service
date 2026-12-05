# STT-Benchmark mit Docker Compose

Einmalige Jobs, ein Modell zur Zeit. Nur der Download-Container hat Netzwerkzugriff und sieht keine Aufnahmen. Modellgewichte werden separat und mit festgelegten Revisionen abgelegt. Die Inferenz-Container laufen offline, ohne veröffentlichte Ports und ohne Docker-Socket. Der Host benötigt nur Docker Compose; die Modell-Runtimes werden im Image installiert. `scoring.py` enthält die gemeinsame WER-Normalisierung, `tests/` ausschließlich schnelle Tests ohne Modellgewichte.

## Eingaben

Alle Befehle aus dem Repository-Hauptverzeichnis ausführen:

```bash
export HOST_UID=$(id -u) HOST_GID=$(id -g)
mkdir -p umsetzung/benchmarks/modelle exchange/out/asr-vergleich/results
```

`exchange/out/asr-vergleich/` enthält auf dem Testrechner schon das Manifest und sechs WAVs. Bei einem frischen Clone eigene Dateien einlegen, oder absolute Pfade als `BENCH_DATA`, `BENCH_RESULTS` und optional `BENCH_MODELS` exportieren (Verzeichnisse vorher anlegen). `BENCH_RESULTS` sollte nicht auf ein Verzeichnis mit persönlichen Aufnahmen zeigen. Eingabe: PCM16-Mono-WAV, 16 kHz, bis 45 Sekunden. `manifest.json` ist eine JSON-Liste:

```json
[{"id":"clip-01","suite":"meeting","audio":"clip-01.wav","reference":"Hier steht das geprüfte Transkript."}]
```

## Ein Compose-File pro Modell

```bash
model=parakeet
docker compose -f "umsetzung/benchmarks/compose.$model.yml" run --rm --build download
docker compose -f "umsetzung/benchmarks/compose.$model.yml" run --rm --build benchmark
```

| Compose-Modell | Laufzeit | Gerät |
|---|---|---|
| `parakeet` | Sherpa-ONNX INT8, Parakeet TDT v3 | CPU |
| `cohere` | Cohere Transcribe 2B mit dem INT8-Export des Sherpa-ONNX-Projekts | CPU |
| `granite-ctc` | Granite 5.0 TurboCTC 470M, multilingual, FP32 | CPU |
| `granite` | Granite Speech 5.0 2B BF16 | GPU |
| `qwen` | Qwen3-ASR 1.7B BF16 | GPU |
| `voxtral` | Voxtral Mini 3B BF16 | GPU |
| `voxtral-realtime` | Voxtral Mini 4B Realtime, Community-Export W4A16, vLLM (experimentell) | GPU |
| `voxtral-realtime-native` | Offizielles Voxtral Mini 4B Realtime BF16 (Transformers 5.20.2); Datei- oder Streaming-Lauf | GPU |

CPU-Standard: sechs Threads (`BENCH_THREADS`). Die One-shot-Container werden mit `--rm` nach dem Lauf entfernt, die Modellgewichte und Ergebnisse bleiben lokal.

Qwen, Voxtral Mini 3B und Granite 2B lassen sich im gleichen Compose-File statt mit `benchmark` mit `benchmark-cpu` in FP32 starten, ohne GPU-Freigabe. Die CPU-Container haben ein 28-GiB-RAM-Limit. `compose.whisper.yml` nutzt die vorhandenen lokalen Whisper-Gewichte und das gebaute STT-Image: `benchmark` startet FP16 auf GPU, `benchmark-cpu` INT8 auf CPU. Lade- und Aufwärmzeit sind separat aufgeführt; die Datei-Messwerte enthalten den RAM-Höchststand des Prozesses und für GPU-Läufe den in 250-ms-Abständen gemessenen zusätzlichen Geräteverbrauch (Näherung, ohne parallele GPU-Läufe sinnvoll).

NVIDIA Container Toolkit erforderlich. Das Modell läuft in BF16 mit Batch 1, ohne automatischen CPU-Offload. Der Runner rechnet mit maximal 14 GB Gesamtbudget und mindestens 1 GiB freiem VRAM, prüft den Platz vor dem Modellladen und verkleinert den erlaubten PyTorch-Speicher, wenn weniger frei ist. Der PyTorch-Grenzwert umfasst nicht Kontext und sonstige externe CUDA-Allokationen; dafür werden zusätzlich 768 MiB eingeplant. Das ist kein Treiber-Hardlimit. Bei knappem Speicher oder paralleler GPU-Last nicht starten. Ein knappes Gerät kann einen Lauf wegen des Limits ablehnen oder mit CUDA-OOM abbrechen; dann nicht die Reserve herabsetzen.

Falls auf diesem Rechner VRAM fehlt, laufende Aufträge erst abschließen lassen und den GPU-STT-Analysecontainer nur nach Freigabe stoppen. Die Benchmarks stoppen oder starten keine produktiven Dienste. Voxtral Realtime BF16 passte auf der RTX 5070 Ti bei gestopptem GPU-STT-Dienst ins Budget.

`voxtral-realtime` ist blockiert: vLLM 0.19.0 erkennt den Konfigurationstyp `voxtral_realtime` des W4A16-Exports nicht. Der Start scheiterte vor der Inferenz; Image und inkompatible Gewichte wurden entfernt. Bei `voxtral-realtime-native` misst `benchmark` die Verarbeitung kompletter Clips. `benchmark-live` gibt Audioblöcke erst dann an das Modell weiter, wenn sie bei Echtzeit-Zuspielung verfügbar wären. Gemessen werden der erste nichtleere Text und der Nachlauf nach Audioende. Der Test nutzt die Transformers-Streaming-API direkt im Container, keine Netzwerk-, Mikrofon-, UI- oder WebSocket-Strecke.

Die CPU-Läufe von Voxtral Mini 3B und die GPU-Läufe von Voxtral Realtime sind verschiedene Modelle. Der W4A16-Export der Realtime-Variante nutzt in diesem Setup CUDA und wird nicht ersatzweise als CPU-Modell gewertet.

Ergebnisse der kombinierten Reihe: je Konfiguration eine JSON-Datei unter `exchange/out/asr-vergleich/vergleich/results/`. Die Messung enthält WER, RTF, Prozess-RAM und bei GPU-Läufen die Näherung für den zusätzlichen Geräteverbrauch; bei PyTorch zusätzlich die Allocator-Spitze. Aufwärmlauf und Ladezeit gehen nicht in den Datei-RTF ein. Keine Transkripte werden in den Ergebnisdateien gespeichert. Details stehen im [Vergleichsbericht](../asr-benchmark.md).

Für die kombinierte Vergleichsreihe werden beide Sätze im selben Manifest gefahren, aber getrennt bewertet. Die Laufzeitspalte summiert alle Clips nach einem ausgeschlossenen Aufwärmlauf. Einheiten: GiB für RAM und VRAM; der zusätzliche VRAM-Wert basiert auf dem freien Gerätespeicher vor dem Lauf und dem niedrigsten gemessenen freien Wert. Kurze Spitzen können unentdeckt bleiben. Beispielausgabe erzeugen:

```bash
python3 umsetzung/benchmarks/report.py exchange/out/asr-vergleich/vergleich/results
```

Mit bereits heruntergeladenen Gewichten startet `bash umsetzung/benchmarks/run-series.sh` die reguläre Datei-Vergleichsreihe nacheinander. Einzelne Konfigurationen lassen sich gezielt starten:

```bash
bash umsetzung/benchmarks/run-series.sh voxtral:cpu
bash umsetzung/benchmarks/run-series.sh voxtral-realtime-native
bash umsetzung/benchmarks/run-series.sh voxtral-realtime-native:live
```
