# Konzept: Transkription mit Sprechererkennung im KI-Labor

## Roadmap: drei getrennte Phasen

| Phase | Lieferumfang | Abnahme |
|---|---|---|
| **1 – Datei-Analyse-API** | MP3, MP4 und WAV hochladen → Job-ID → Status abfragen → JSON-Transkript mit Zeitmarken und anonymen Labels wie `SPEAKER_01` separat abholen. Noch keine Stimmprofile, Namen oder Live-Verarbeitung. | Dieselbe deutsche Aufnahme mit mindestens drei Personen in allen drei Formaten testen. Sprecherwechsel, Wiederkehr eines Sprechers und Überlappungen prüfen. Verarbeitung nach Neustart ohne Internet nachweisen. |
| **2 – Sprecherdatenbank** | Nach der Analyse Labels manuell Personenprofilen zuordnen und mehrere bestätigte Proben aus unterschiedlichen Aufnahmen verwalten. Optional bis zu drei unterschiedliche Profilkandidaten pro Label mit Ähnlichkeitswert ausgeben. Keine automatische Namensvergabe. | Auf neuen Aufnahmen mit bekannten und unbekannten Personen prüfen, ob mehrere Proben den Top-3-Abgleich verbessern. Einzelne Proben und ganze Profile müssen löschbar sein. |
| **3 – Live-Streaming** | Audio fortlaufend per WebSocket annehmen und Transkriptsegmente mit Sprecherlabels zeitversetzt ausgeben. Vorläufige und stabile Segmente unterscheiden. Optional lokal gespeicherte Sessions über Phase 1 nachverarbeiten. | Ende-zu-Ende-Verzögerung und Sprecherzuordnung mit mindestens drei Personen messen; 3–8 Sekunden für stabile Segmente sind ein Pilotziel. Die Datei-API bleibt unverändert. |

Alle Phasen laufen lokal ohne Cloud oder Internet im Betrieb. Ein Hugging-Face-Token für die einmalige Modellbeschaffung ist zulässig.

## Empfehlung: Bestehende Offline-Lösung zuerst testen

**[Speakr](https://github.com/murtaza-nasir/speakr) (AGPL-3.0) plus [whisperx-asr-service](https://github.com/murtaza-nasir/whisperx-asr-service) (MIT)** deckt den gewünschten Ablauf am besten ab. Speakr ist die Client-API mit Bearer-Tokens, Nutzerrechten und persistenten Stimmprofilen. WhisperX/pyannote läuft als interner Inferenzdienst und wird nicht direkt für Clients freigegeben. Kein OpenAI- oder anderer Cloud-Schlüssel nötig. Zusammenfassungen, KI-Titel und weitere LLM-Funktionen im Pilot deaktivieren bzw. ausschließlich lokal anbinden.

| Schritt | [Native Speakr-API](https://murtaza-nasir.github.io/speakr/user-guide/api-reference/) |
|---|---|
| MP3, MP4 oder WAV hochladen | `POST /api/v1/recordings/upload` (Multipart `file`) → `202` mit `id`; diese dient als Job-Referenz. |
| Status abfragen | `GET /api/v1/recordings/{id}/status` |
| Transkript abrufen | `GET /api/v1/recordings/{id}/transcript?format=json` → Zeitmarken, anonymes Label und, wenn zugeordnet, Profil-ID und Name. |
| Sprecherprofile | `/api/v1/speakers` verwaltet Sprecher; `PUT /api/v1/recordings/{id}/speakers/assign` ordnet Labels in einer Aufnahme zu. Speakr baut Stimmprofile aus bestätigten Zuordnungen und kann sie in anderen Aufnahmen wiederverwenden. Für WhisperX muss die Rückgabe der Sprecher-Embeddings aktiviert werden (`ASR_RETURN_SPEAKER_EMBEDDINGS=true` in Speakr). |

**Grenze:** In der öffentlichen v1-API ist kein eigener Upload-Endpunkt für Referenzproben dokumentiert. Der vorhandene Weg ist: Probe als Aufnahme hochladen, diarisierten Sprecher bestätigen und dadurch das Profil aufbauen. Speakr speichert Profil-Embeddings; die zugrunde liegende Aufnahme unterliegt separaten Aufbewahrungsregeln. Falls eine separat gespeicherte, direkt hochladbare Sammlung von Audio-Referenzen Pflicht wird, einen schmalen separaten Profilservice vorsehen. Nicht voraussetzen, dass Speakr über seine öffentliche API alle Rohproben oder überlappenden Sprecherintervalle exportiert.

### Offline-Bereitstellung und Alternativen

- **Festgelegt:** Ein Hugging-Face-Token für die einmalige Modellbeschaffung ist zulässig. Damit bleibt pyannote Community-1 die erste Wahl für den Datei-Pilot. Den Token nur bei der Beschaffung verwenden, nicht ins Repository, Container-Image oder die Laufzeitkonfiguration übernehmen. Die Anforderung bleibt: kein Internet und keine Cloud-Dienste im laufenden Betrieb.
- **Offline-Betrieb:** Laufzeit-Images und Modellartefakte mit Versionsstand, Prüfsummen und Lizenzhinweisen außerhalb des isolierten Systems beschaffen und importieren. [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) (Gewichte CC BY 4.0, Bibliothek MIT) erfordert beim offiziellen Erstbezug ein Hugging-Face-Konto und die Annahme der Zugangsbedingungen. Danach vom lokalen Pfad/Cache laden, keine Laufzeit-Tokens für externe Dienste einrichten, `HF_HUB_OFFLINE=1` und `PYANNOTE_METRICS_ENABLED=0` setzen und ausgehenden Internetverkehr sperren. Offline-Start nach Neustart und Transkription testen. Open-Source-Lizenzen des Codes sind getrennt von Modelllizenzen und Zugangskonditionen zu prüfen.
- **Option für CPU oder einen anderen Modellbezug:** [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (Apache-2.0) bleibt eine lokale Diarisierungsalternative, ist aber für den Pilot nicht wegen des Modellzugangs nötig. Ein [Segmentation-ONNX-Paket](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-segmentation-models) steht als öffentliches GitHub-Artefakt bereit; den konkreten Satz aus Segmentierungs- und Embedding-Gewichten samt Lizenzhinweisen festschreiben. Ein eigener API-Worker könnte [faster-whisper](https://github.com/SYSTRAN/faster-whisper) mit einem lokalen Modellordner nutzen. Das ersetzt nicht die Speakr-API oder deren Profilverwaltung. Wer auch proprietäre GPU-Laufzeitkomponenten ausschließt, sollte eine CPU-Konfiguration prüfen und die Leistung auf Laboraufnahmen messen.
- **NVIDIA nur als Vergleichskandidat:** Nemotron 3 Diarization ist lokal ausführbar, die Gewichte stehen aber unter OpenMDW 1.1. Nicht ohne separate Lizenzfreigabe zum Bestandteil des Open-Source-Standardstacks machen. Kommerzielle und Cloud-Dienste sind aus dem Zielstack ausgeschlossen.

## Ziel und Modellwahl

Die API nimmt **eine MP3-, MP4- oder WAV-Datei** entgegen und liefert ein chronologisches Transkript mit Sprecher-ID sowie Start- und Endzeit je Textabschnitt auf der Zeitachse der Originaldatei. Der Dienst soll in deutschsprachigen Meetings und Podcasts **3–8 Personen pro Aufnahme** auseinanderhalten. Dieselbe Person behält auch über Pausen hinweg dieselbe ID. Die Anzahl wird normalerweise geschätzt, nicht auf drei festgesetzt. Klarnamen sind kein Bestandteil des MVP; für freiwillig registrierte Personen kann eine spätere Erweiterung Namen vorschlagen.

| Aufgabe | Empfehlung |
|---|---|
| Was wurde gesagt? | Lokales WhisperX bzw. faster-whisper mit lokalem Modell. Den bestehenden Labor-Whisper nur als Vergleich oder optionalen Altpfad behalten; er liefert im getesteten API-Schema keine Zeitmarken. |
| Wer sprach wann? | Lokal: pyannote Community-1, alternativ sherpa-onnx mit separat geprüften Gewichten. Einsatz mit drei bis acht Personen qualifizieren. |
| Welche bekannte Person ist das? | Speakr-Stimmprofile oder, bei eigener Profilverwaltung, [SpeechBrain ECAPA-TDNN](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb) (Gewichte Apache-2.0) als Testmodell. Keine Embeddings unterschiedlicher Modellversionen mischen; Treffer für deutsche Aufnahmen kalibrieren. |

## Verarbeitung

1. **Audio vorbereiten:** Ein Upload erzeugt einen Job. Mit FFmpeg MP3/WAV dekodieren bzw. aus MP4 die Audiospur extrahieren; keine Videodaten an Whisper senden. Ungültige Dateien und MP4 ohne Audiospur ablehnen. Audio in eine gemeinsame Zeitbasis bringen: 16 kHz Mono-PCM für Diarisierung, MP3 für den Labor-Whisper. Den Zeitversatz einer Audiospur gegenüber dem Videostart berücksichtigen. Wenn getrennte Mikrofonspuren verfügbar sind, Originalspuren behalten und ihre Kanalinformation für die Zuordnung nutzen, statt sie vorschnell zu mischen.
2. **Diarisieren und transkribieren:** Der Diarisierer liefert anonyme Sprecherintervalle; diese dürfen sich überlappen. Mit einem zeitmarkenfähigen ASR können beide Schritte unabhängig laufen. Bei langen Dateien bekommen Teilstücke absolute Offsets; die Diarisierung muss über die Aufnahme hinweg konsistente IDs behalten.
3. **Text zuordnen:** Wörter anhand der zeitlichen Überdeckung zuordnen. Grobe Whisper-Segmente über mehrere Sprecherwechsel nicht einfach dem längsten Sprecher zuschlagen. Zweifelhafte Stellen markieren oder ausgewählte, möglichst überlappungsfreie Ausschnitte erneut transkribieren. Sprecherdiarisierung trennt keine Audiospuren: Bei gleichzeitigem Sprechen kann der Dienst zwei aktive Personen anzeigen, ohne zuverlässig zu wissen, von wem jedes Wort stammt.
4. **Nur beim optionalen Altpfad über den vorhandenen Labor-Whisper:** Der Live-Test am 27.11.2026 ergab für `response_format=verbose_json` mit Wort- und/oder Segmentzeitmarken jeweils HTTP 200, aber nur `text` und `filename`. In diesem Fall zuerst die gesamte Datei diarisieren, dann zusammenhängende, überlappungsfreie Sprecherabschnitte als MP3 an Whisper senden. Die Zeitmarken stammen dann nur von den Ausschnitten; mehr Aufrufe und weniger Sprachkontext sind Nachteile. Der lokale Standardstack braucht diesen Umweg nicht.

## Sprecher nach der Analyse benennen und Profile verbessern

Dieser Abschnitt gehört zu **Phase 2**. In Phase 1 bleiben alle Sprecherlabels anonym, auch wenn die gewählte Software bereits Profilfunktionen anbietet.

- **Zuerst anonym diarisieren:** Die Erstanalyse gruppiert Abschnitte nach akustischem Sprechermuster und liefert aufnahmelokale Labels wie `SPEAKER_01`. Gleichlautende Labels aus zwei Aufnahmen haben keine gemeinsame Bedeutung. Vor der Namenszuordnung repräsentative Stellen anhören; bei einem vermischten Label erst die betroffenen Segmente korrigieren, nicht den ganzen Cluster einer Person zuweisen.
- **Danach manuell zuordnen:** Für `(recording_id, speaker_label)` ein vorhandenes Personenprofil auswählen oder ein neues anlegen. Die beständige `person_id` bleibt vom Anzeigenamen und vom lokalen Sprecherlabel getrennt. In Speakr dafür die Sprecherzuordnung der Aufnahme nutzen. Beim Pilot prüfen, ob beim Benennen automatisch Profilmerkmale gespeichert werden; reine Transkriptkorrekturen und bewusste Freigaben für den Profilaufbau sollen unterscheidbar sein.
- **Mehrere bestätigte Proben übernehmen:** Aus bereits analysierten Aufnahmen gezielt saubere Abschnitte einer Person ins Profil aufnehmen. Möglichst unterschiedliche Sitzungen und Mikrofone wählen, keine überlappenden, verrauschten oder fast identischen Ausschnitte. Herkunft, Zeitbereich und Modellversion nachvollziehbar halten. Falsche Proben müssen entfernbar sein; ein unbestätigter automatischer Treffer darf nie selbst zur Referenz werden. Das ergänzt die Referenzdatenbank, trainiert aber weder Whisper noch den Diarisierer neu.
- Pro Sprecher-ID mehrere saubere, nicht überlappende Ausschnitte mit den freigegebenen Profilen aus der lokalen Datenbank vergleichen. **Bis zu drei unterschiedliche Personenprofile pro Sprecher-ID**, absteigend nach Ähnlichkeit, nicht drei einzelne Stimmproben. Mehrere Proben derselben Person fließen in deren Profilbewertung ein. Das ist eine Rangliste, keine automatische Namensvergabe; Transkript und Profil bleiben unverändert, bis jemand die Zuordnung bestätigt.
- Vorerst `similarity_score` zurückgeben, keine Prozentwahrscheinlichkeit vortäuschen. Echte Wahrscheinlichkeiten erst nach Kalibrierung mit unabhängigen deutschen Aufnahmen bekannter und unbekannter Personen; die Top-3-Werte werden nicht künstlich auf 100 % normiert. Bei schwachen oder widersprüchlichen Treffern die Rangliste als `uncertain` kennzeichnen. Bei zu wenig sauberem Audio oder ohne freigegebene Profile bleibt die Liste leer (`insufficient_audio` bzw. `no_profiles`). Unbekannte Personen müssen keinem Kandidaten zugeordnet werden.
- Standardmäßig ohne Namensabgleich starten. Für biometrische Stimmprofile vorab Rechtsgrundlage und Datenschutzfreigabe klären; Zugriff, Aufbewahrung und Löschung für Audio und Profile getrennt regeln. Stimmenprofile verschlüsselt und getrennt speichern, nie in Logs oder an Whisper übertragen. Kein Einsatz zur Authentifizierung; eine Aufnahme oder synthetische Stimme ist kein Identitätsnachweis.

**Eigene Profilverwaltung nur bei Bedarf:** `POST /v1/speakers` legt ein Profil mit Anzeigename und Projektzugehörigkeit an. `POST /v1/speakers/{id}/samples` übernimmt eine freigegebene Einsprecher-Probe, validiert sie und erzeugt ein versioniertes Embedding. `DELETE /v1/speakers/{id}/samples/{sample_id}` bzw. `DELETE /v1/speakers/{id}` löscht Proben bzw. Profile einschließlich zugehöriger Embeddings. Für kleine Bestände reicht SQLite plus ein optionaler, verschlüsselter lokaler Audiospeicher; keine externe Vektordatenbank nötig. Im Job-Ergebnis bleiben aufnahmelokales Label und beständige Profil-ID getrennt; kein automatisches Nachlernen aus unbestätigten Treffern.

## Betrieb und Schnittstelle

Für eine Eigenimplementierung: **FastAPI + Job-Queue + lokale Worker**. Der Worker lädt versionierte Modelle aus lokalen Verzeichnissen und begrenzt parallel laufende Jobs. Upload-Limits, Timeouts, Löschfristen und Zugriff pro Job vorsehen. Der bestehende Whisper-Endpunkt bleibt unverändert.

### Bestehende Lösungen und Standards

| Lösung | Was bereits vorhanden ist | Was für das Labor offen bleibt |
|---|---|---|
| [whisperx-asr-service v0.5.0](https://github.com/murtaza-nasir/whisperx-asr-service/releases/tag/v0.5.0) (MIT, selbst hostbar) | `POST /jobs` → Job-ID, `GET /jobs/{id}` → Status und Fortschritt, `GET /jobs/{id}/result` → Transkript. Lokales WhisperX mit pyannote; Sprecherlabels und Wortzeitmarken. | Nächster Treffer für den gewünschten Ablauf. Alpha, keine integrierte Authentifizierung oder Job-Eigentümerprüfung. Nutzt nicht den vorhandenen Labor-Whisper und nicht Nemotron. Alle drei Uploadformate mit derselben deutschen Mehrsprecheraufnahme testen. |
| [Speechmatics Batch API](https://docs.speechmatics.com/speech-to-text/batch/output) (kommerziell) | `POST /v2/jobs`, `GET /v2/jobs/{id}`, `GET /v2/jobs/{id}/transcript`; [MP3, MP4 und WAV](https://docs.speechmatics.com/speech-to-text/batch/input) sowie [Diarisierung](https://docs.speechmatics.com/speech-to-text/batch/batch-diarization); Bearer-Auth bei SaaS, [On-Prem-Option](https://docs.speechmatics.com/deployments). | Gute API-Referenz oder Kaufalternative, aber kein Wiederverwenden des Labor-Whisper. On-Prem-Authentifizierung und Funktionsumfang hängen vom Deployment ab. |
| [NVIDIA Nemotron Transcribe NIM](https://docs.nvidia.com/nim/speech/latest/reference/api-references/asr/nemotron-transcribe.html) | Datei-Inferenz per `POST /v1/audio/transcriptions`, optional Sprecherzuordnung und Wortzeitmarken. | NVIDIA-Alternative für die Verarbeitung, keine separate Job-/Status-/Ergebnis-API. Ersetzt Whisper, statt es zu ergänzen. |

Kein gemeinsamer Transkriptions-Jobstandard legt diese Routen oder das Sprecher-JSON fest. Für einen eigenen Dienst gilt: [HTTP 202 Accepted](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.3) mit Verweis auf die Statusressource für die Annahme nutzen, den Vertrag per [OpenAPI](https://spec.openapis.org/oas/latest.html) dokumentieren und HTTP-Fehler bei Bedarf als [Problem Details nach RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html) ausgeben. Die OpenAI-Route `/v1/audio/transcriptions` ist eine verbreitete Schnittstelle für direkte Transkription, aber kein kompatibler Ersatz für die Job-Routen.

**Entscheidung für den Pilot:** Speakr plus lokales WhisperX mit der nativen API evaluieren. Nur wenn Referenzproben-Upload, Eigentümerregeln oder das Ausgabeformat damit nicht passen, einen Adapter oder eigenen Dienst bauen. Die folgenden Routen sind der Entwurf für den eigenen Dienst, nicht die Speakr-API.

### API-Vertrag

| Methode und Route | Verhalten |
|---|---|
| `POST /v1/transcription-jobs` | Nimmt `multipart/form-data` mit `file` (MP3, MP4 oder WAV) und optional `num_speakers` entgegen. Sobald Upload und Job gespeichert sind: `202 Accepted` mit `job_id`, `state: queued`, `state_url` und `result_url`. Die Verarbeitung läuft im Hintergrund. |
| `GET /v1/transcription-jobs/{job_id}/state` | Gibt `200 OK` mit `job_id`, `state`, ggf. `stage` oder bei Fehlschlag `error` zurück. Enthält kein Transkript. |
| `GET /v1/transcription-jobs/{job_id}/result` | Gibt bei `completed` das Ergebnis als `200 OK` zurück. Bei noch laufenden oder fehlgeschlagenen Jobs: `409 Conflict` mit aktuellem `state` und dem Fehlercode `result_not_ready` bzw. `job_failed`. Der Abruf verbraucht das Ergebnis nicht; bis zum Ablauf der Aufbewahrungsfrist kann es mehrfach abgeholt werden. |

**Statuswerte:** `queued` → `processing` → `completed` oder `failed`. Während `processing` zeigt `stage` den Schritt: `preparing`, `diarizing`, `transcribing` oder `finalizing`. `completed` wird erst gesetzt, nachdem das Ergebnis gespeichert wurde. Markierte Überlappungen gehören zum Ergebnis und gelten nicht als Jobfehler. Fehlerantworten enthalten einen stabilen Code und eine kurze Meldung ohne interne Details. Nicht vorhandene, abgelaufene oder nach Einführung der Authentifizierung fremde Job-IDs liefern `404 Not Found`.

**Zugriff:** Der erste Pilot läuft nur intern mit vertrauenswürdigen Clients. Später senden Clients bei **allen drei Routen** `Authorization: Bearer <access-token>`. Das Token authentifiziert den Client; Status und Ergebnis sind nur für dessen eigene Jobs abrufbar. Ohne gültiges Token antwortet die geschützte API mit `401 Unauthorized`. Die `job_id` ist kein Zugangsschlüssel. Der separate Labor-Whisper-Token bleibt serverseitig und wird nie an Clients ausgegeben.

Das JSON-Ergebnis enthält `speaker_turns` (auch Überlappungen), `text_segments` (mit Zeitbereich, `speaker_id` oder unklar) und bei aktiviertem Profilabgleich `speaker_matches`: pro `speaker_id` ein `status` und `candidates` mit bis zu drei Einträgen (`person_id`, `display_name`, `similarity_score`). Kein Eintrag ersetzt das anonyme Label. Im Speakr-Pilot prüfen, ob die native API diese Rangliste ohne automatische Zuordnung liefern kann; andernfalls ist sie Teil eines Adapters oder eigenen Abgleich-Endpunkts. Markdown ist als Export für OpenNotebook vorgesehen; zunächst Dateiimport statt Änderungen am bestehenden STT-Client.

Beispiel für `text_segments` (Zeiten in Sekunden):

```json
[
  {"start": 0.8, "end": 3.6, "speaker_id": "SPEAKER_01", "text": "Ich eröffne die Runde.", "attribution": "assigned"},
  {"start": 4.1, "end": 6.2, "speaker_id": "SPEAKER_02", "text": "Dann beginne ich mit dem Bericht.", "attribution": "assigned"},
  {"start": 6.2, "end": 7.1, "speaker_id": null, "text": null, "attribution": "overlap"}
]
```

`attribution: assigned` bedeutet, dass Text einem Sprecherabschnitt zugeordnet wurde, nicht, dass die Zuordnung verifiziert ist. `overlap` mit `text: null` markiert bewusst nicht transkribierte Überlappung; die aktiven Sprecher bleiben in `speaker_turns` sichtbar.

## Ausbaustufe: Live-Transkription mit Zeitversatz

Die Datei-API bleibt unverändert. Ein separater lokaler Streaming-Worker nimmt fortlaufend Audio an und liefert schon während der Aufnahme Text mit Sprecherlabels. Zum Start sendet der Client Audioblöcke per WebSocket (PCM, 16 kHz, mono); bei Video extrahiert ein Client oder ein lokaler Adapter die Audiospur. Zunächst keine beliebigen Stream-URLs serverseitig abrufen. Die Verbindung funktioniert im internen Netz ohne Internet oder Cloud.

| Schnittstelle (Entwurf) | Funktion |
|---|---|
| `POST /v1/transcription-streams` | Erstellt eine Session mit eigener `stream_id` und WebSocket-URL. Authentifizierung und Projektzugehörigkeit wie bei der Datei-API. |
| WebSocket `/v1/transcription-streams/{stream_id}/audio` | Client sendet Audioblöcke und zum Schluss ein `end`-Signal. Server liefert JSON-Ereignisse `segment.partial`, `segment.final`, `stream.completed` oder `stream.error`. |
| `GET /v1/transcription-jobs/{job_id}/result` | Optional nach Session-Ende: gespeichertes Audio als normalen Datei-Job nachverarbeiten. Die `job_id` wird im Abschlussereignis angegeben, wenn Nachverarbeitung vereinbart wurde. Ohne ausdrückliche Speicherung bleiben Audiodaten nur im Verarbeitungspuffer. |

- **Vorläufig und stabil getrennt:** `segment_id`, `start`, `end`, `text` und aufnahmelokales `speaker_label` pro Ereignis. `partial` kann Text und Sprecher ändern; `final` ist im Live-Feed stabil, aber nicht automatisch korrekt. Das optionale Offline-Transkript ist ein separates Ergebnis und darf genauer sein.
- **Versatz messen:** Zunächst wenige Sekunden Puffer ausprobieren, z. B. **3–8 Sekunden** für stabile Segmente als Pilotziel, nicht als Zusage. Die Ende-zu-Ende-Verzögerung vom erfassten Audio bis zur Ausgabe für vorläufigen Text und stabile Segmente getrennt messen (Median und P95). Sprecherwechsel, Übersprechen und 3–8 Teilnehmer auch unter Parallelbetrieb testen. Bei Überlast den Puffer begrenzen und Fehler melden, statt immer weiter hinterherzulaufen.
- **Sprecherprofile:** Dieselbe freigegebene Teilnehmerliste wie im Dateimodus verwenden, jedoch nur kompatible Embeddings des gleichen Modells und derselben Version vergleichen. Ein Name kann erst nach genügend sauberer Sprache vorgeschlagen werden; kurze oder unklare Beiträge behalten das anonyme Label. Kein Nachlernen aus dem Live-Stream.
- **Technischer Kandidat:** [WhisperLiveKit](https://github.com/QuentinFuxa/WhisperLiveKit) (Projektcode Apache-2.0) als lokalen Streaming-Prototyp mit Diarisierung und deutschem Whisper testen. Für die ausgewählte Version die Lizenzen von Backend, Diarisierer und Gewichten separat prüfen. Alternative: eine lokale Streaming-ASR mit [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) und separater Online-Diarisierung, wenn ein geeignetes deutschsprachiges Streaming-Modell verfügbar und freigegeben ist. Speakr bleibt Kandidat für Datei-Jobs und Profilverwaltung, nicht Voraussetzung für die Live-Inferenz.

## Pilot und Abnahme

1. **Durchgängiger Format-Test:** Dieselbe freigegebene Dreieraufnahme als MP3, MP4 und WAV über die API verarbeiten. Prüfen, dass Text, Zeitachse und Sprecherzuordnung zusammenpassen; anonyme IDs dabei je Job anhand der Sprecher vergleichen, nicht anhand ihrer Schreibweise. Auch MP4 ohne Ton und beschädigte Dateien testen.
2. **Diarisierung vergleichen:** pyannote und die sherpa-onnx-Option mit identischem Audio und identischer Auswertung testen. Deutsche Aufnahmen mit drei, vier, sechs und acht Personen abdecken: kurze Einwürfe, ähnliche Stimmen, Lautstärkeunterschiede, Hall, Übersprechen und lange Gesprächspausen. Die Auswertung nach Sprecherzahl und Aufnahmequalität aufschlüsseln.
3. **Messbar abnehmen:** Diarisierungsfehlerrate (DER, mit ausgewiesener Behandlung von Überlappungen), Sprecherzählfehler, sprecherzugeordnete Wortfehlerrate (z. B. cpWER) sowie Laufzeit pro Audiominute messen. Roh-WER separat ausweisen, damit Text- und Zuordnungsfehler nicht verwechselt werden. Erst nach der Baseline verbindliche Qualitätsgrenzen für die Laboraufnahmen festlegen.
4. **Kandidatenliste prüfen:** Dieselben Testaufnahmen einmal mit einer und einmal mit mehreren bestätigten Proben pro Person auswerten. Bekannte und unbekannte Stimmen aus anderen Sessions als bei Registrierung und Kalibrierung verwenden. Messen, wie oft die richtige Person auf Platz 1 bzw. unter den ersten drei liegt und wie oft unbekannte Stimmen fälschlich als starker Treffer erscheinen. Keine automatische Namenszuordnung aktivieren.
5. **Offline und Zugriff prüfen:** Container ohne Internetzugang und ohne vorhandene Laufzeit-Sitzung neu starten; Upload, Status, Abruf, Profilabgleich und Löschung testen. Mit zwei separaten Tokens prüfen, dass fremde Transkripte und Profile nicht erreichbar sind. Das Löschen einer Audiodatei und das Löschen des zugehörigen Profils sind separate Prüffälle.
