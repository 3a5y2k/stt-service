# Diarisierungsvergleich: Deutsch vor Englisch

DER (Diarization Error Rate, niedriger ist besser) misst verpasste Sprache, fälschlich erkannte Sprache und falsche Sprecherzuordnung. Das ist weder die Wortfehlerrate noch die Genauigkeit einer Namenszuordnung.

| Benchmark | pyannote Community-1 | NVIDIA | Aussage |
|---|---:|---:|---|
| [raven.eval: CALLHOME-de](https://github.com/PhilflowIO/raven.eval/blob/master/BENCHMARKS.md), 120 deutsche Telefonaufnahmen | 16,08 % | 8,98 % (älteres Streaming Sortformer 4spk v2, 30,4 s Eingabepuffer) | Gleiche Dateien und Auswertung, 250 ms Grenztoleranz, Überlappungen mitgezählt. Bis zu vier Sprecher im Datensatz; kein Beleg für das 8-Sprecher-Modell oder deutsche Meetings. |
| [Soniqo: Deutsch](https://soniqo.audio/benchmarks/diarization), 12 CALLHOME-Aufnahmen | 20,22 % | 7,21–7,32 % (Nemotron 3 INT8, Core ML/MLX) | Kleiner Telefonie-Ausschnitt im Benchmark eines Tool-Anbieters; das Ergebnis gilt nicht ungeprüft für die CUDA-Ausführung im Labor. |
| [Soniqo: Englisch](https://soniqo.audio/benchmarks/diarization), 48 Aufnahmen | 15,22 % | 10,24–10,31 % (Nemotron 3 INT8, Core ML/MLX) | Englischer Ausschnitt desselben Benchmarks. |
| [raven.eval: AMI IHM](https://github.com/PhilflowIO/raven.eval/blob/master/BENCHMARKS.md), 16 englische Vierermeetings | 13,10 % | 23,03 % (älteres Streaming Sortformer 4spk v2) | Umgekehrtes Ergebnis für das ältere Modell, bei gleichem Scorer und 250 ms Grenztoleranz. |

Das [NVIDIA-Paper](https://arxiv.org/html/2611.12246v1#S2.T1) meldet für Nemotron 3 gegenüber Sortformer v2.1 Verbesserungen auf AMI und NOTSOFAR-1. Es ist kein direkter Vergleich gegen Community-1 auf deutschen Mehrsprecher-Meetings. Werte aus verschiedenen Auswertungen nicht direkt gegeneinander rechnen.

## Konsequenz für Phase 1

**Laborbefund für `Meeting.mp3`:** Die Aufnahme hat drei bestätigte Sprecher. Community-1 lieferte in drei identischen Offline-Läufen jeweils zwei Labels (109 Sprecherabschnitte); Nemotron 3 jeweils drei Labels (156 Sprecherabschnitte). Damit trifft Nemotron 3 für diese Datei die bestätigte Sprecherzahl. Die Zuordnung einzelner Abschnitte und Wörter ist noch nicht gegen eine manuelle Referenz geprüft. Die Aufnahme und Rohresultate sind nicht Teil des Repositorys.

Community-1 als unkomplizierte WhisperX-Baseline behalten. Nemotron 3 nach Lizenzprüfung (OpenMDW 1.1) als austauschbaren Diarisierer mitprüfen, statt die integrierte Variante ohne Vergleich festzuschreiben. Beide mit identischer lokaler ASR und Zuordnungslogik auf derselben RTX 5070 Ti **nacheinander** betreiben. Deutsche Laborgespräche mit 3–4 und 5–8 Personen getrennt auswerten, vor allem kurze Einwürfe und Überlappungen; englische Aufnahmen als Zweitprüfung. DER mit fester Grenztoleranz und Überlappungsregel, falsch zugeordnete Wörter, Laufzeit und VRAM-Spitze messen. Der vorhandene Recherchebefund rechtfertigt den A/B-Test, ersetzt ihn aber nicht.
