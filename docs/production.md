# CPU-Produktion

Der Produktions-Override benötigt weder Traefik noch einen anderen Reverse Proxy. API und UI werden über die in `.env` konfigurierten Host-Adressen und Ports veröffentlicht.

## Konfiguration

```dotenv
API_BIND=0.0.0.0
API_PORT=9010
UI_BIND=0.0.0.0
UI_PORT=9011
STT_API_TOKEN=<Ausgabe von openssl rand -hex 32>
STT_CPUS=8
STT_MEMORY_LIMIT=28g
STT_MEMORY_RESERVATION=12g
OMP_NUM_THREADS=8
UI_CPUS=2
UI_MEMORY_LIMIT=1500m
```

Start:

```bash
docker compose -f compose.yml -f compose.prod.yml up -d --build
```

Der Override erzwingt einen API-Token, aktiviert CPU/INT8, setzt Ressourcenlimits und konfiguriert Neustartrichtlinien. Das Backend bleibt ausschließlich im internen Compose-Netz. `/health` ist ohne Token erreichbar; alle fachlichen API-Routen benötigen `Authorization: Bearer <token>`.

## Prüfung

```bash
curl -fsS http://127.0.0.1:9010/health
curl -fsS -H "Authorization: Bearer $STT_API_TOKEN" \
  http://127.0.0.1:9010/v1/speakers
curl -I http://127.0.0.1:9011/
```

Die Standardkonfiguration stellt kein TLS bereit. Für Zugriffe außerhalb eines vertrauenswürdigen Netzes muss TLS separat vorgeschaltet werden. Ein solcher Reverse Proxy und dessen Domains bleiben bewusst außerhalb dieses Repositorys.
