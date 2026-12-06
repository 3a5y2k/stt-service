# Sicherheit und Datenschutz

- Produktion verlangt einen zufälligen `STT_API_TOKEN`; der Token bleibt serverseitig und wird von der UI nicht an Browser ausgegeben.
- Die Standard-Compose-Dateien terminieren kein TLS. Für Zugriffe außerhalb eines vertrauenswürdigen Netzes muss der Betreiber TLS über einen vorgeschalteten Reverse Proxy oder eine gleichwertige Infrastruktur bereitstellen. Backend und persistente Datenbanken werden nicht direkt veröffentlicht.
- Der gemeinsame API-Token trennt keine Mandanten. Job- und Profilberechtigungen für mehrere externe API-Clients sind noch nicht implementiert.
- UI-Sitzungen laufen nach acht Stunden ab; Schreibanfragen besitzen Same-Origin-Schutz.
- Stimmprofile sind biometrische Daten. Rechtsgrundlage, Einwilligung, Zugriff, Verschlüsselung, Aufbewahrung und Löschung müssen vor Produktivbetrieb festgelegt sein.
- Stimmähnlichkeit ist kein Identitätsnachweis und darf nicht zur Authentifizierung verwendet werden.
- Keine Tokens, Aufnahmen, Transkripte, Embeddings, SQLite-Dateien oder Modellgewichte committen.
- Modellgewichte und Container-Images müssen mit Herkunft, Version und Lizenz dokumentiert werden.
- URL-Import nur für rechtmäßig abrufbare Inhalte aktivieren; die UI benötigt dafür ausgehenden Internetzugriff.
- `/health` enthält nur Betriebszustand und bleibt für Orchestrierung ohne Token erreichbar.
