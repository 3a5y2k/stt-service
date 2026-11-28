# Offline-Smoke-Test: Diarisierung auf der RTX 5070 Ti

Beide Modelle liefen in separaten GPU-Containerläufen mit `--network none`, lokalen Gewichten und ohne Hugging-Face-Token zur Laufzeit. Basisimage: `learnedmachine/whisperx-asr-service:0.5.0-blackwell`.

| Diarisierer | Ergebnis auf derselben 27,25-s-Probe | PyTorch: maximal reservierter GPU-Speicher |
|---|---|---:|
| pyannote Community-1 (`3533c8c`) | 2 Labels; erste und dritte synthetische Stimmvariante zusammengefasst | 2.406 MiB |
| Nemotron 3 (`52a4326`, Transformers 5.20.2) | 2 Labels; dieselben Varianten zusammengefasst | 416 MiB |

Die Probe bestand aus drei eSpeak-Varianten mit je zwei Beiträgen. Das prüft den technischen Ablauf, nicht die Erkennungsqualität für drei echte Personen. VRAM-Werte gelten nur für diese Diarisierungsläufe, nicht für die ganze Transkriptionspipeline oder längere Dateien.

Das Basisimage benötigt für Nemotron zusätzlich `librosa` und dessen Abhängigkeiten. Bei Community-1 warnte das Image vor fehlendem `libnvrtc.so.13` beim eingebauten Audio-Decoder; mit bereits dekodiertem Audio im Speicher lief die Pipeline durch. Der unveränderte WhisperX-Dienst verlangt in seinem Diarisierungspfad laut Code `HF_TOKEN`; die tokenfreie Inferenz ist bisher über den direkten lokalen pyannote-Modellpfad nachgewiesen, nicht über die Job-API. Community-1 und Nemotron liegen aktuell im temporären Pilotverzeichnis unter `/tmp/opencode/speaker-pilot`; keine dauerhafte Installation.

Offen: echte deutsche Mehrsprecheraufnahmen, komplette Datei-API für MP3/MP4/WAV, ASR und Wortzuordnung, VRAM-Messung der vollständigen Pipeline sowie Inferenztests für weitere Modelle.
