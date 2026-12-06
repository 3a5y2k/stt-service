# Anforderungen und Status

## Ziel

Der Dienst verarbeitet lokale Audio- und Videodateien zu einem chronologischen Transkript mit Wortzeitmarken und aufnahmelokalen Sprecherlabels. Bekannte Stimmen können nur anhand ausdrücklich bestätigter Proben vorgeschlagen werden. API und UI funktionieren zur Laufzeit ohne Cloud- oder Internetzugriff; lediglich Modellbeschaffung und der optionale URL-Import benötigen Netz.

## Umgesetzter Funktionsumfang

| Anforderung | Status |
|---|---|
| MP3, MP4, WAV und FLAC als Datei-Job verarbeiten | umgesetzt |
| Job-ID, Fortschritt, Ergebnis und fünf Tage Aufbewahrung | umgesetzt |
| WhisperX `large-v3`, Deutsch/Englisch, Wortzeitmarken | umgesetzt |
| Nemotron 3 mit anonymen Labels und bis zu acht Sprechern | umgesetzt |
| Jobs und Ergebnisse über Neustarts erhalten | umgesetzt |
| Lokale Personenprofile und getrennte Referenzproben | umgesetzt |
| Proben nur nach expliziter Einsprecher-Bestätigung speichern | umgesetzt |
| Bis zu drei unbestätigte Profilkandidaten je Sprecherlabel | umgesetzt |
| Keine automatische Namensvergabe oder automatisches Nachlernen | umgesetzt |
| Matching auf einen Zeitbereich von 2–60 Sekunden begrenzen | umgesetzt |
| Zustandsbehaftetes PCM-WebSocket-Streaming | umgesetzt |
| Live-Aufträge gegenüber wartenden Datei-Aufträgen priorisieren | umgesetzt; kein garantierter Maximalversatz |
| STT Studio mit lokalen Nutzern und Rollen | umgesetzt |
| Upload, Wellenform, Wiedergabe, Korrektur und Export | umgesetzt |
| Externe Job-ID aus einem anderen Client übernehmen | umgesetzt, ohne Audiovorschau-Import |
| Bearer-Token für die API | umgesetzt; `/health` bleibt öffentlich |
| CPU/INT8 und optional GPU/FP16 | umgesetzt |
| Offline-Inferenz mit lokalen Modellverzeichnissen | umgesetzt |

## Verbindliche Grenzen

- Sprecherdiarisierung beantwortet „wer spricht wann“, nicht zweifelsfrei „welche reale Person ist das“.
- Ähnlichkeitswerte des Stimmenabgleichs sind keine Wahrscheinlichkeiten und nicht als Authentifizierung geeignet.
- Überlappende Sprache kann mehrere aktive Personen enthalten, ohne jedes Wort sicher einer Stimme zuzuordnen.
- Live-Segmente können an Blockgrenzen unvollständig sein; verbindliche Ergebnisse entstehen über einen Datei-Job.
- Profile, Stimmproben, Jobs und UI-Vorschauen haben getrennte Lösch- und Aufbewahrungsregeln.
- Die API besitzt einen gemeinsamen Installationstoken, aber noch keine Mandanten- oder Job-Eigentümertrennung. Diese übernimmt derzeit die UI nur für über sie registrierte Jobs.

## Noch offene Abnahmen

- Qualität auf unabhängig korrigierten deutschen Meetings mit 3–8 Personen, Übersprechen und schlechten Mikrofonen messen.
- DER, cpWER, Sprecherzählfehler sowie Top-1/Top-3- und False-Accept-Raten getrennt ausweisen.
- Tokenrotation, Backup/Restore und Löschkonzept auf dem Produktionsserver üben.
- Ende-zu-Ende-Latenz über Browser, Reverse Proxy und reale Mikrofonstrecke messen.
- Biometrie-, Datenschutz- und Lizenzfreigabe vor produktiver Speicherung echter Stimmprofile dokumentieren.
