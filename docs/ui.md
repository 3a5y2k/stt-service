# STT Studio

STT Studio ist Bestandteil desselben Compose-Projekts, besitzt aber eine eigene Sicherheits- und Datenebene. Es hat keinen Docker-Socket und greift nur über das authentifizierte API-Gateway auf die Inferenz zu.

## Rollen

| Nutzer | Administrator |
|---|---|
| eigene UI-Jobs sehen und hochladen | alle UI-Jobs sehen |
| Audio hören, korrigieren und exportieren | Backend-Verbindung und Fachwörter verwalten |
| Profile zuordnen und Stimmen abgleichen | Profile und bestätigte Stimmproben verwalten |

Konten werden mit gesalzenen Scrypt-Hashes in `ui/secrets/users.json` gespeichert:

```bash
mkdir -p ui/secrets
python3 ui/users.py admin admin
python3 ui/users.py test user
```

## Abläufe

- Upload von MP3, MP4, WAV oder FLAC bis 100 MiB.
- Optional Fachwörter, Profilabgleich und Suchintervall aktivieren.
- Wellenform, farbige Sprechersegmente, Wiedergabetempo und Schleife verwenden.
- Text und Sprecherlabel lokal korrigieren; Markdown oder JSON exportieren.
- Ein anonymes Label manuell einem Profil zuordnen.
- Saubere Ausschnitte einzeln anhören und ausdrücklich als Stimmprobe bestätigen.
- Öffentliche Einzelvideos von YouTube, Vimeo oder Dailymotion importieren, sofern Download und Verarbeitung erlaubt sind; kein DRM, Login, Livestream oder Playlist.
- Externe API-Job-ID als Admin übernehmen; dabei wird keine Audiovorschau kopiert.

Das UI-Datenvolume enthält Jobbesitz, Korrekturen, Backend-Token und temporäre Vorschauen und ist daher wie ein Geheimnis zu behandeln.
