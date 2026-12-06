# PeyPoints / Lealtad CoDi — Core Backend (Ruta 1)

Backend transaccional para **Hackatón México 2026** construido con **FastAPI**, **SQLModel**, **HTTPX**, **Standard Webhooks** y **WebSockets** para orquestar cobros CoDi vía **Pey** (`POST /codi/pn`, `POST /codi/qr`) y un **Motor de Lealtad Strategy** multirregla.

## Demo en Vivo

- **Consola Interactiva (CoDi + Tablero WebSocket):** [https://hackathon.atomsdemo.com](https://hackathon.atomsdemo.com)
- **Documentación Interactiva API (Swagger / OpenAPI):** [https://api-hackathon.atomsdemo.com/docs](https://api-hackathon.atomsdemo.com/docs)
- **Healthcheck en Producción:** [https://api-hackathon.atomsdemo.com/health](https://api-hackathon.atomsdemo.com/health)

## Estructura del Proyecto

```text
peypoints-backend/
├── app/
│   ├── __init__.py
│   ├── config.py              # Configuración vía .env (Pydantic Settings)
│   ├── database.py            # Engine SQLite WAL / Postgres-ready y sesiones
│   ├── models.py              # 5 tablas: negocios_config, clientes, ordenes, ledger_puntos, recompensas_canjeadas
│   ├── schemas.py             # Contratos REST Pydantic
│   ├── pey_client.py          # Cliente httpx.AsyncClient con pool y reintentos (mock / test / live)
│   ├── loyalty_engine.py      # Motor Strategy (POINTS, VISITS, SPEND_GOAL, MEMBERSHIP)
│   ├── webhooks.py            # Receptor POST /webhooks/pey con validación Standard Webhooks HMAC-SHA256
│   ├── ws_manager.py          # ConnectionManager WebSocket (/ws/tablero)
│   ├── main.py                # Ensamblado FastAPI, middlewares y endpoints REST/WS
│   └── static/
│       └── dev_console.html   # Consola interactiva local para probar CoDi + WebSockets
├── scripts/
│   ├── setup-local.cmd        # Instalación e inicialización automática en Windows
│   ├── start-local.cmd        # Arranque rápido de localhost en Windows
│   └── start-tunnel.cmd       # Túnel HTTPS con Cloudflare Tunnel para Pey / Hostinger
├── tests/
│   └── test_peypoints.py      # Suite pytest end-to-end
├── Dockerfile                 # Imagen lista para producción (Render / Railway / Fly.io / VPS)
├── .env.example               # Plantilla de entorno local
├── .env.production.example    # Plantilla segura de producción con CORS para Hostinger
├── seed.py                    # Script semilla idempotente
├── requirements.txt           # Dependencias fijadas (Windows / macOS / Linux)
└── pyproject.toml             # Configuración de ruff, mypy y pytest
```

## Arranque Rápido en Windows

1. **Configurar entorno local, poblar base semilla y validar tests (primera vez):**
   ```powershell
   .\scripts\setup-local.cmd
   ```

2. **Iniciar el servidor en `localhost:8000`:**
   ```powershell
   .\scripts\start-local.cmd
   ```
   - **Consola Interactiva (CoDi + WebSocket en vivo):** `http://localhost:8000/dev-console`
   - **Swagger UI (OpenAPI):** `http://localhost:8000/docs`
   - **Healthcheck:** `http://localhost:8000/health`
   - **WebSocket del tablero:** `ws://localhost:8000/ws/tablero`

## Arranque Rápido en macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp -n .env.example .env
.venv/bin/python seed.py
.venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Modos de Pey (`PEY_MODE`)

- `PEY_MODE=mock` (por defecto): No requiere conexión a Banxico; genera `pey_transaction_id` y `qr_data` simulados y permite confirmar pagos desde `/dev-console` o con `POST /api/dev/simular-pago/{num_ref}` usando firma criptográfica Standard Webhooks real.
- `PEY_MODE=test` / `PEY_MODE=live`: Conecta con `https://api.pey.mx/codi/pn` y `/codi/qr` usando `PEY_API_KEY_TEST` o `PEY_API_KEY_LIVE` y valida webhooks reales con `PEY_WEBHOOK_SECRET` (`whsec_...`).

## Túnel HTTPS para Webhooks Reales y Pruebas Externas

En otra ventana de terminal (con `start-local.cmd` encendido):
```powershell
winget install --id Cloudflare.cloudflared -e   # Solo la primera vez si no lo tienes
.\scripts\start-tunnel.cmd
```
Obtendrás una URL pública `https://xxxx.trycloudflare.com` compatible con HTTPS y `wss://` para registrar `https://xxxx.trycloudflare.com/webhooks/pey` en el dashboard de Pey.

## Despliegue con Hostinger Web / Cloud Hosting (hPanel)

Los planes **Web / Cloud Hosting de Hostinger (hPanel)** alojan de forma óptima tu **Frontend estático** (`public_html` con SSL y CDN), pero no ejecutan demonios persistentes Python ASGI (`uvicorn`) ni proxy de WebSockets (`/ws/tablero`). Sigue este esquema desacoplado:

1. **Frontend en Hostinger hPanel (`https://tudominio.com`):**
   - Sube el build estático de tu Frontend (o `app/static/dev_console.html` durante las primeras pruebas) a `public_html` desde el Administrador de Archivos de hPanel.
2. **Backend FastAPI (`api.tudominio.com` o URL HTTPS):**
   - **Para pruebas inmediatas / Demo:** Usa la URL HTTPS generada por `.\scripts\start-tunnel.cmd` como URL base del API en tu Frontend.
   - **Para operación 24/7 sin encender tu PC:** Sube este repositorio (incluye `Dockerfile`) a un servicio de contenedores gratuito/ligero como **Render** o **Railway**, carga las variables de `.env.production.example` (`ALLOW_DEV_SIMULATION=false`, `CORS_ORIGINS=https://tudominio.com`) y en **Hostinger hPanel -> Dominios -> Editor de Zona DNS** crea un registro `CNAME` con nombre `api` apuntando al host asignado por tu contenedor.

## Pruebas y Calidad

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app seed.py
```
