# Deutsche STT-Testreihe

Ziel: Textqualität und Laufzeit verschiedener ASR-Modelle auf identischem Audio vergleichen. Die Sprechertrennung und der Profilabgleich sind **nicht** Teil des ersten Vergleichs. Kein Testmaterial, Referenztext oder Modellgewicht in Git ablegen.

Die [separaten Docker-Compose-Dateien pro Modell](../../benchmarks/README.md) führen Parakeet, Cohere und Granite TurboCTC auf der CPU sowie Qwen, Voxtral und Granite 2B auf der GPU aus. Sie benötigen keine laufende STT-Instanz, öffnen keine Ports und haben keinen Zugriff auf Job- oder Sprecherprofil-Volumes.

## Vergleich auf denselben 18 Clips

Sechs Interviewausschnitte (313 Referenzwörter) und zwölf vorgeschnittene Sprecherabschnitte (181 Referenzwörter), insgesamt rund 189 s Audio. Referenz: veröffentlichte WebVTT-Untertitel. CPU: Core Ultra 7 265K, sechs Threads; GPU: RTX 5070 Ti. Ein Lauf je Konfiguration, nach Aufwärmen. Die Zeit summiert die Verarbeitung der Clips ohne Modellstart, Aufwärmlauf oder API-Upload. RAM ist der maximale Prozess-RSS, VRAM die zusätzliche Gerätebelegung, geschätzt aus 250-ms-Stichproben einschließlich Modellladen. CPU-Läufe ohne GPU-Zugriff.

| Modell / Konfiguration | Interview-WER | Sprecherabschnitte-WER | Zeit | RAM max. | VRAM zusätzlich max. |
|---|---:|---:|---:|---:|---:|
| **Parakeet TDT v3 INT8, CPU** | 10,22 % | **13,26 %** | **3,80 s** | **1,61 GiB** | – |
| Granite TurboCTC 470M FP32, CPU | 14,38 % | 14,36 % | 4,67 s | 3,68 GiB | – |
| Whisper large-v3 FP16, GPU | 12,46 % | 14,36 % | 7,32 s | 3,97 GiB | 4,84 GiB |
| Granite Speech 2B BF16, GPU | 15,34 % | 18,23 % | 9,46 s | 5,38 GiB | 4,85 GiB |
| Qwen3-ASR 1.7B BF16, GPU | 13,10 % | 13,81 % | 9,70 s | 5,08 GiB | 4,83 GiB |
| Voxtral Mini 3B BF16, GPU | 13,42 % | 16,57 % | 10,63 s | 5,73 GiB | 9,30 GiB |
| Cohere Transcribe INT8, CPU | 15,34 % | 16,57 % | 22,07 s | 3,93 GiB | – |
| Voxtral Mini 4B Realtime BF16, GPU (Datei) | **9,90 %** | 16,02 % | 54,66 s | 9,34 GiB | 8,92 GiB |
| Whisper large-v3 INT8, CPU | 11,82 % | 14,36 % | 77,57 s | 6,01 GiB | – |
| Granite Speech 2B FP32, CPU | 15,02 % | 18,23 % | 114,97 s | 14,09 GiB | – |
| Qwen3-ASR 1.7B FP32, CPU | 12,46 % | 13,81 % | 121,87 s | 12,87 GiB | – |
| Voxtral Mini 3B FP32, CPU | 14,38 % | 16,02 % | 305,44 s | 26,97 GiB | – |

**Empfehlung:** Parakeet INT8 zuerst als ASR für die von Nemotron geschnittenen Meeting-Abschnitte erproben; WeSpeaker für die Zuordnung zu gespeicherten Stimmen unverändert lassen. Parakeet war auf diesen Abschnitten am genauesten und zugleich am schnellsten. Der Interviewvorsprung von Voxtral 4B entspricht nur einem Wortfehler (31 statt 32). Auch Parakeets Vorsprung gegenüber Qwen auf den Sprecherabschnitten entspricht nur einem Wortfehler (24 statt 25). Vor einem Backend-Wechsel auf echten Meetings mit korrigierten Referenzen, automatischen Schnitten, Überlappungen und Fachwortschatz prüfen. Der Dateitest bewertet weder Sprechertrennung noch Identität oder Zeitmarkenqualität.

Die beobachtete freie VRAM-Reserve lag selbst beim GPU-Lauf mit dem höchsten Zusatzverbrauch über 4 GiB. Die bis zu 26,97 GiB Prozess-RAM des Voxtral-CPU-Laufs liegen dagegen nahe am 28-GiB-Containerlimit. Die erhaltenen Aggregate stehen in der Tabelle; neu erzeugte Roh-JSONs und Modellrevisionen werden lokal unter `benchmarks/results/` abgelegt und nicht versioniert.

## Streaming mit Echtzeit-Zuspielung

Voxtral Mini 4B Realtime BF16 verarbeitete alle 18 Clips auch blockweise. Die Audioblöcke wurden dem Modell erst zum jeweiligen Wiedergabezeitpunkt übergeben. Nach Aufwärmen erschien der erste nichtleere Teiltext bei allen Clips, im Median nach **1,26 s**. Die endgültige Ausgabe kam im Median **0,40 s nach Audioende**. Die WER blieb gegenüber dem Dateilauf gleich: **9,90 %** bei Interviewausschnitten, **16,02 %** bei Sprecherabschnitten, **12,15 %** über alle Referenzwörter.

Der Lauf benötigte **9,34 GiB Prozess-RAM** und beobachtet maximal **8,96 GiB zusätzlichen VRAM**; mindestens **5,31 GiB VRAM** blieben frei. Gemessen wurde eine einzelne Session direkt über die Transformers-API im Container. Browser, Mikrofon, WebSocket, parallele Dateijobs und längere Meetings waren nicht Teil der Messung. Der W4A16/vLLM-Lauf bleibt separat blockiert.

```bash
bash benchmarks/run-series.sh voxtral-realtime-native:live
```

## Erste Datei-Messung

Sechs deutsche Interviewclips (121 Sekunden, 313 Referenzwörter, veröffentlichte WebVTT-Untertitel):

| Modell | Wortfehlerrate | Verarbeitungszeit | RTF |
|---|---:|---:|---:|
| Whisper large-v3, GPU | 12,46 % | 4,48 s | 0,037 |
| Parakeet INT8, CPU (6 Threads) | 10,22 % | 2,46 s | 0,020 |
| Qwen3-ASR 1.7B BF16, GPU | 13,10 % | 5,72 s | 0,047 |
| Voxtral Mini 3B 2507 BF16, GPU | 13,42 % | 6,38 s | 0,053 |
| Granite TurboCTC 470M FP32, CPU | 14,38 % | 2,81 s | 0,023 |
| Granite Speech 5.0 2B BF16, GPU | 15,34 % | 5,83 s | 0,048 |
| Cohere Transcribe INT8, CPU | 15,34 % | 13,54 s | 0,112 |

Der Whisper-Lauf misst über die lokale API inklusive Upload und Audioaufbereitung. Die Kandidaten messen den lokalen Lauf im Container ohne Upload; die Laufzeiten sind deshalb kein reiner Modellvergleich. Voxtral reservierte maximal 9.194 MiB im PyTorch-Allocator. Dafür wurde nur der Whisper-Analysecontainer vorübergehend gestoppt und danach wieder gestartet. Die kleine Stichprobe mit Untertiteln ersetzt keinen Test mit manuell geprüften Meetingtranskripten.

| Lauf | Kandidat | Konfiguration |
|---|---|---|
| Referenz GPU / CPU | Whisper large-v3 | Aktuelles Backend: CUDA FP16 bzw. CPU INT8 |
| Erster CPU-Kandidat | [Parakeet TDT 0.6B v3](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8) | Sherpa-ONNX INT8, feste CPU-Threadzahl |
| Erster GPU-Kandidat | [Qwen3-ASR 1.7B](https://huggingface.co/Qwen/Qwen3-ASR-1.7B) | Transformers BF16, Batch 1, zunächst kurze Ausschnitte |
| GPU-Dateivergleich (Mistral) | [Voxtral Mini 3B 2507](https://huggingface.co/mistralai/Voxtral-Mini-3B-2507) | BF16, Batch 1, dieselben Clips; laut Modellkarte ca. 9,5 GB VRAM, daher nicht parallel zum laufenden Whisper-GPU-Dienst einplanen |
| Weitere CPU-Kandidaten | [Cohere Transcribe 2B INT8](https://k2-fsa.github.io/sherpa/onnx/cohere_transcribe/pretrained.html), [Granite TurboCTC 470M](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc) | Sherpa-ONNX mit `de` bzw. Transformers FP32, multilingualer Checkpoint |
| Weiterer GPU-Kandidat | [Granite Speech 5.0 2B](https://huggingface.co/ibm-granite/granite-speech-5.0-2b) | Transformers BF16, Batch 1, Deutsch explizit vorgeben |
| Experimenteller Live-Test (Mistral) | [Voxtral Mini 4B Realtime 2602 W4A16](https://huggingface.co/pavanperi/Voxtral-Mini-4B-Realtime-2602_W4A16_G128) | Der Community-Export scheitert bei vLLM 0.19.0 an `voxtral_realtime`, bevor die Inferenz beginnt. Das Image und die inkompatiblen Gewichte wurden entfernt. |
| Alternativer Datei-Test (Mistral) | [Voxtral Mini 4B Realtime 2602](https://huggingface.co/mistralai/Voxtral-Mini-4B-Realtime-2602) | Offizielles BF16-Modell via Transformers, Start nur mit ausreichender VRAM-Reserve. Der Modus wertet ganze Clips aus; kein Ersatz für den Live-Latenztest. |

**GPU-Budget: höchstens 14 GB VRAM für den gesamten Testprozess**, einschließlich Modell, Laufzeit, Cache und Audioverarbeitung. Vor jedem Lauf den tatsächlich freien VRAM prüfen und mindestens 1 GB frei lassen. Ist weniger frei, sinkt das Testbudget entsprechend. Belegung beim Laden und während der Inferenz messen; Modelle, die nicht mit ausreichend Reserve hineinpassen, nicht starten. Die Größe einer Gewichtsdatei allein ist kein Nachweis. Laufende Dienste werden für die Testreihe nicht automatisch gestoppt.

Bei 9.540 MiB freiem VRAM bleiben nach Abzug von 1.024 MiB Reserve höchstens 8.516 MiB (rund 8,3 GiB) zusätzlich für den Test. Bei dieser Belegung Voxtral Mini 3B BF16 überspringen und mit Parakeet auf der CPU anfangen.

## Ablauf

1. Ausgangsmessung: freigegebene Interviews mit veröffentlichten Untertiteln. Für eine belastbare Rangliste zusätzlich unabhängig korrigierte Referenzen aus echten Meetings mit Fachwörtern, Zahlen, Sprecherwechseln und schlechten Mikrofonen verwenden. Pro Aufnahmetyp separat berichten. Aufnahmen derselben Quelle sind keine unabhängigen Stichproben.
2. Einen fixen Satz an Mono-WAVs in `benchmarks/data/` und ein JSON-Manifest als Liste mit `id`, `suite`, relativem `audio`-Pfad und `reference` ablegen. Jede Variante erhält dieselben Dateien, kein Glossar im ersten Lauf. Modellrevision, Runtime, Präzision, Gerät und Threadzahl notieren. Ein Begleitlauf kann später Fachwortlisten prüfen.
3. Pro Konfiguration nur ein Kandidat, kein paralleler Dateijob. Gewärmte Läufe vergleichen; für einen stabilen Geschwindigkeitsvergleich mehrfach wiederholen. Wortfehlerrate WER (Einfügen, Löschen, Ersetzen), Echtzeitfaktor RTF (Verarbeitungszeit / Audiolänge), maximale RAM-/VRAM-Belegung und Fehler erfassen. Die einfache WER-Normalisierung entfernt Großschreibung und Satzzeichen, unterscheidet aber Ziffern von Zahlwörtern. Das Skript erfasst WER und RTF, Speicher separat messen.
4. Die besten Kandidaten separat im Livebetrieb prüfen: Zeit bis zum ersten Text, Median/P95 nach Blockende, Datei-Mischlast und Wortzeitmarken. Parallel die bisherige Nemotron-Sprechertrennung konstant lassen. Offline-RTF ist keine Live-Latenz.

Baseline gegen den lokalen STT-Dienst:

```bash
python3 benchmarks/scoring.py benchmarks/data/manifest.json \
  benchmarks/results/whisper-gpu.json --model whisper-1
```

Andere lokale Modelle können über einen OpenAI-kompatiblen Loopback-Endpunkt (`--base`) oder über `--predictions` bewertet werden. Letzteres erwartet je Clip-ID `{"text": "...", "wall_s": 1.23}`; die Laufzeitmessung liegt dann beim Adapter. Vor breiteren Läufen GPU- und Plattenplatz erneut prüfen; Modelle nacheinander laden.

## Sprecherbezogener Zusatztest

Zwölf 2–22 Sekunden lange Clips aus zwei Dialogen werden an den veröffentlichten Sprecher-Zeitmarken geschnitten. Der Lauf misst, ob das ASR-Modell bereits zugeordnete kurze Sprecherabschnitte verständlich transkribiert. Die Schnitte stammen aus dem WebVTT, nicht aus einer automatischen Sprechertrennung; deshalb misst der Test weder Diarisierung noch Identitätserkennung. Für den Echtbetrieb erst Nemotron und den Profilabgleich unverändert lassen und anschließend prüfen, ob Wort- bzw. Segmentzeitmarken mit den automatisch erkannten Sprecherwechseln zusammenpassen.

Die Ergebnisse auf diesen zwölf Abschnitten stehen in der gemeinsamen Tabelle oben.
