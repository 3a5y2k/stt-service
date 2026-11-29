# Deutsche STT-Testreihe

Ziel: Textqualität und Laufzeit verschiedener ASR-Modelle auf identischem Audio vergleichen. Die Sprechertrennung und der Profilabgleich sind **nicht** Teil des ersten Vergleichs. Kein Testmaterial, Referenztext oder Modellgewicht in Git ablegen.

| Lauf | Kandidat | Konfiguration |
|---|---|---|
| Referenz GPU / CPU | Whisper large-v3 | Aktuelles Backend: CUDA FP16 bzw. CPU INT8 |
| Erster CPU-Kandidat | [Parakeet TDT 0.6B v3](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8) | Sherpa-ONNX INT8, feste CPU-Threadzahl |
| Erster GPU-Kandidat | [Qwen3-ASR 1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) | Transformers BF16, Batch 1, zunächst kurze Ausschnitte |
| Zweite Runde | [Cohere Transcribe 2B](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026), [Granite Speech 5.0 2B](https://huggingface.co/ibm-granite/granite-speech-5.0-2b) | Je ein GPU-Modell, Cohere ggf. mit separat gewährtem Zugriff |

## Ablauf

1. Pilot: freigegebene Interviews mit veröffentlichten Untertiteln. Für eine belastbare Rangliste zusätzlich unabhängig korrigierte Referenzen aus echten Meetings mit Fachwörtern, Zahlen, Sprecherwechseln und schlechten Mikrofonen verwenden. Pro Aufnahmetyp separat berichten. Aufnahmen derselben Quelle sind keine unabhängigen Stichproben.
2. Einen fixen Satz an Mono-WAVs in `exchange/out/asr-vergleich/` und ein JSON-Manifest als Liste mit `id`, `suite`, relativem `audio`-Pfad und `reference` ablegen. Jede Variante erhält dieselben Dateien, kein Glossar im ersten Lauf. Modellrevision, Runtime, Präzision, Gerät und Threadzahl notieren. Ein Begleitlauf kann später Fachwortlisten prüfen.
3. Pro Konfiguration nur ein Kandidat, kein paralleler Dateijob. Gewärmte Läufe vergleichen; für einen stabilen Geschwindigkeitsvergleich mehrfach wiederholen. Wortfehlerrate WER (Einfügen, Löschen, Ersetzen), Echtzeitfaktor RTF (Verarbeitungszeit / Audiolänge), maximale RAM-/VRAM-Belegung und Fehler erfassen. Die einfache WER-Normalisierung entfernt Großschreibung und Satzzeichen, unterscheidet aber Ziffern von Zahlwörtern. Das Skript erfasst WER und RTF, Speicher separat messen.
4. Die besten Kandidaten separat im Livebetrieb prüfen: Zeit bis zum ersten Text, Median/P95 nach Blockende, Datei-Mischlast und Wortzeitmarken. Parallel die bisherige Nemotron-Sprechertrennung konstant lassen. Offline-RTF ist keine Live-Latenz.

Baseline gegen den lokalen STT-Dienst:

```bash
python3 umsetzung/pilot/asr_benchmark.py exchange/out/asr-vergleich/manifest.json \
  exchange/out/asr-vergleich/whisper-gpu.json --model whisper-1
```

Andere lokale Modelle können über einen OpenAI-kompatiblen Loopback-Endpunkt (`--base`) oder über `--predictions` bewertet werden. Letzteres erwartet je Clip-ID `{"text": "...", "wall_s": 1.23}`; die Laufzeitmessung liegt dann beim Adapter. Vor breiteren Läufen GPU- und Plattenplatz erneut prüfen; Modelle nacheinander laden.
