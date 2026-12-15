import json
import time
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select
from standardwebhooks.webhooks import Webhook
from starlette.websockets import WebSocketDisconnect

from app.auth import hash_password
from app.config import COMPROMISED_PUBLIC_WEBHOOK_SECRET, Settings, get_settings
from app.database import get_session
from app.main import app, pey_client, rate_limiter
from app.models import (
    Cliente,
    ClienteNegocioSaldo,
    EstadoOrden,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    NivelVIP,
    Orden,
    RecompensasCanjeadas,
    RolUsuario,
    Usuario,
)
from app.pey_client import PeyAPIError, PeyClient


@pytest.fixture(name="session")
def session_fixture() -> Generator[Session, None, None]:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(test_engine)
    with Session(test_engine) as session:
        negocio = NegocioConfig(
            id=1,
            nombre_negocio="Sin Culpa Coffee & Bakery",
            modo_lealtad=ModoLealtad.VISITS.value,
            regla_json={
                "visitas_meta": 5,
                "monto_minimo_ticket": 0.01,
                "premio_descripcion": "Bebida Gratis de 12 oz",
            },
            activo=True,
            periodo_bloqueo_dias=30,
        )
        cliente = Cliente(
            telefono="7221234567",
            nombre="Mauricio Martínez",
            visitas_acumuladas=4,
        )
        admin = Usuario(
            username="admin",
            nombre="Admin Test",
            password_hash=hash_password("AdminPass123!"),
            rol=RolUsuario.ADMIN.value,
            negocio_id=1,
            activo=True,
        )
        cajero = Usuario(
            username="cajero",
            nombre="Cajero Test",
            password_hash=hash_password("CajeroPass123!"),
            rol=RolUsuario.CAJERO.value,
            negocio_id=1,
            activo=True,
        )
        session.add(negocio)
        session.add(cliente)
        session.add(admin)
        session.add(cajero)
        session.commit()
        yield session


@pytest.fixture(name="client")
def client_fixture(session: Session) -> Generator[TestClient, None, None]:
    rate_limiter.reset()

    def get_session_override() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_session] = get_session_override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return str(res.json()["access_token"])


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _sign_webhook(payload: dict, timestamp: int | None = None, msg_id: str | None = None):
    settings = get_settings()
    wh = Webhook(settings.pey_webhook_secret)
    ts = timestamp if timestamp is not None else int(time.time())
    mid = msg_id or f"msg_{uuid.uuid4().hex[:10]}"
    raw_body = json.dumps(payload).encode("utf-8")
    sig = wh.sign(msg_id=mid, timestamp=datetime.fromtimestamp(ts, tz=UTC), data=raw_body)
    headers = {
        "webhook-id": mid,
        "webhook-timestamp": str(ts),
        "webhook-signature": sig,
        "content-type": "application/json",
    }
    return raw_body, headers


def test_healthcheck(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["db_connected"] is True
    assert body["negocios_configurados"] == 1


def test_b1_autenticacion_roles_y_proteccion_escalada_admin(client: TestClient) -> None:
    # Sin token -> 401
    assert client.get("/api/ordenes").status_code == 401
    assert client.get("/api/negocio/config").status_code == 401
    assert client.get("/api/clientes").status_code == 401

    cajero_token = _login(client, "cajero", "CajeroPass123!")
    admin_token = _login(client, "admin", "AdminPass123!")

    # Cajero no puede modificar configuración del negocio ni crear usuarios -> 403
    r_cfg = client.put(
        "/api/negocio/config",
        headers=_auth_headers(cajero_token),
        json={"modo_lealtad": "POINTS", "regla_json": {"porcentaje_cashback": 0.05}},
    )
    assert r_cfg.status_code == 403

    r_usr = client.post(
        "/api/auth/usuarios",
        headers=_auth_headers(cajero_token),
        json={
            "username": "intruso",
            "nombre": "Intruso",
            "password": "Password123!",
            "rol": "ADMIN",
        },
    )
    assert r_usr.status_code == 403

    # Caja negra: registro público intentando escalar a ADMIN -> 403
    r_reg_admin = client.post(
        "/api/auth/registro",
        json={
            "username": "atacante",
            "nombre": "Usuario Atacante",
            "password": "Password123!",
            "telefono": "5511223344",
            "rol": "ADMIN",
        },
    )
    assert r_reg_admin.status_code == 403

    # Registro público válido solo crea CLIENTE y solo puede ver su propio teléfono
    r_reg_ok = client.post(
        "/api/auth/registro",
        json={
            "username": "cliente_ok",
            "nombre": "Cliente Demo",
            "password": "Password123!",
            "telefono": "5511223344",
        },
    )
    assert r_reg_ok.status_code == 201
    assert r_reg_ok.json()["rol"] == "CLIENTE"

    cliente_token = _login(client, "cliente_ok", "Password123!")
    assert (
        client.get("/api/clientes/7221234567", headers=_auth_headers(cliente_token)).status_code
        == 403
    )
    assert (
        client.get("/api/auth/me", headers=_auth_headers(admin_token)).json()["rol"] == "ADMIN"
    )


def test_b2_b5_b12_config_segura_y_sin_fallback_mock() -> None:
    # B5: allow_dev_simulation apagado por defecto y forzado a False en producción
    cfg_default = Settings(_env_file=None)  # type: ignore[call-arg]
    assert cfg_default.allow_dev_simulation is False

    # B2: rechazar secreto público o vacío en producción / live
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            app_env="production",
            pey_mode="mock",
            pey_webhook_secret=COMPROMISED_PUBLIC_WEBHOOK_SECRET,
            jwt_secret_key="a" * 40,
        )

    # B12: fallar al arrancar en test/live si falta API key real
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            app_env="development",
            pey_mode="live",
            pey_api_key_live="pey_live_replace_me",
            pey_webhook_secret="whsec_c2VjcmV0b19yZWFsX3BhcmFfcHJ1ZWJhc18yMDI2MTIzNA==",
            jwt_secret_key="b" * 40,
        )

    # P-01: en producción, contraseñas semilla por defecto son rechazadas
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            app_env="production",
            pey_mode="mock",
            pey_webhook_secret="whsec_c2VjcmV0b19yZWFsX3BhcmFfcHJ1ZWJhc18yMDI2MTIzNA==",
            jwt_secret_key="c" * 40,
        )

    # En producción con secretos y contraseñas válidos, allow_dev_simulation=True se apaga
    cfg_prod = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="production",
        pey_mode="mock",
        allow_dev_simulation=True,
        pey_webhook_secret="whsec_c2VjcmV0b19yZWFsX3BhcmFfcHJ1ZWJhc18yMDI2MTIzNA==",
        jwt_secret_key="c" * 40,
        seed_admin_password="ProdAdminSecure2026!",
        seed_cajero_password="ProdCajeroSecure2026!",
    )
    assert cfg_prod.allow_dev_simulation is False

    # B12 en PeyClient: en modo live nunca hace fallback a mock
    cfg_live = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="development",
        pey_mode="live",
        pey_api_key_live="sk_live_real_key_123456",
        pey_webhook_secret="whsec_c2VjcmV0b19yZWFsX3BhcmFfcHJ1ZWJhc18yMDI2MTIzNA==",
        jwt_secret_key="d" * 40,
    )
    pc = PeyClient(cfg_live)
    assert pc._is_mock_mode() is False


def test_doble_confirmacion_cobro_y_qr_persistido(client: TestClient, session: Session) -> None:
    cajero_token = _login(client, "cajero", "CajeroPass123!")
    headers = _auth_headers(cajero_token)

    # Cobrar sin confirmación -> 400
    r_unconfirmed = client.post(
        "/api/ordenes/cobrar",
        headers=headers,
        json={
            "telefono": "5511223344",
            "monto_mxn": 65.0,
            "canal": "QR",
            "concepto": "Latte Sin Culpa",
            "nombre_cliente": "Ander González",
        },
    )
    assert r_unconfirmed.status_code == 400

    # Flujo de doble confirmación en 2 pasos: preparar-cobro -> confirmar
    prep = client.post(
        "/api/ordenes/preparar-cobro",
        headers=headers,
        json={
            "telefono": "5511223344",
            "monto_mxn": 65.0,
            "canal": "QR",
            "concepto": "Latte Sin Culpa",
            "nombre_cliente": "Ander González",
            "negocio_id": 999,  # N1: debe ser ignorado
        },
    )
    assert prep.status_code == 201
    prep_data = prep.json()
    assert prep_data["estado"] == "AWAITING_CONFIRMATION"
    assert prep_data["confirmacion_token"]
    # N1: verificar que negocio 999 NO fue creado
    assert session.get(NegocioConfig, 999) is None

    # Token inválido -> 403
    bad_conf = client.post(
        f"/api/ordenes/{prep_data['num_ref']}/confirmar",
        headers=headers,
        json={"confirmacion_token": "token_invalido_123", "confirmado": True},
    )
    assert bad_conf.status_code == 403

    # Confirmación válida -> despacha cobro QR y persiste qr_data
    conf = client.post(
        f"/api/ordenes/{prep_data['num_ref']}/confirmar",
        headers=headers,
        json={"confirmacion_token": prep_data["confirmacion_token"], "confirmado": True},
    )
    assert conf.status_code == 200
    conf_data = conf.json()
    assert conf_data["estado"] == "PENDING"
    assert conf_data["qr_data"] is not None

    # Consultar la orden conserva qr_data
    orden_res = client.get(f"/api/ordenes/{prep_data['num_ref']}", headers=headers)
    assert orden_res.status_code == 200
    assert orden_res.json()["qr_data"] == conf_data["qr_data"]


def test_validaciones_telefono_mx_simbolo_plus_y_montos(client: TestClient) -> None:
    cajero_token = _login(client, "cajero", "CajeroPass123!")
    headers = _auth_headers(cajero_token)

    invalid_phones = [
        "+527221234567",
        "722+123456",
        "1234567890",  # Prefijo no mexicano
        "0000000000",
        "5555555555",  # Todos iguales
        "5500000000",  # Suscriptor todo ceros
        "8001234567",  # Prefijo no permitido
        "722 123 4567",
    ]
    for phone in invalid_phones:
        res = client.post(
            "/api/ordenes/cobrar",
            headers=headers,
            json={
                "telefono": phone,
                "monto_mxn": 45.0,
                "canal": "PN",
                "concepto": "Cafe",
                "confirmado": True,
            },
        )
        assert res.status_code == 422, f"Debió rechazar teléfono {phone}"

    # Montos inválidos: 0, +65, > 6 dígitos enteros (1000000), > 2 decimales (0.001)
    for bad_amount in [0, -10, "+65.00", 1000000.00, 0.001]:
        res = client.post(
            "/api/ordenes/cobrar",
            headers=headers,
            json={
                "telefono": "7221234567",
                "monto_mxn": bad_amount,
                "canal": "PN",
                "concepto": "Cafe",
                "confirmado": True,
            },
        )
        assert res.status_code == 422, f"Debió rechazar monto {bad_amount}"


def test_b3_b4_n3_b7_webhooks_monto_doble_cobro_y_ws_sanitizado(
    client: TestClient, session: Session
) -> None:
    cajero_token = _login(client, "cajero", "CajeroPass123!")
    headers = _auth_headers(cajero_token)

    # B7: WebSocket sin token debe ser rechazado
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/tablero") as ws_unauth:
            ws_unauth.receive_json()

    with client.websocket_connect(f"/ws/tablero?token={cajero_token}") as ws:
        hello = ws.receive_json()
        assert hello["evento"] == "CONEXION_ESTABLECIDA"

        res = client.post(
            "/api/ordenes/cobrar",
            headers=headers,
            json={
                "telefono": "7221234567",
                "monto_mxn": 100.00,
                "canal": "PN",
                "concepto": "Combo Especial",
                "confirmado": True,
            },
        )
        assert res.status_code == 201
        num_ref = res.json()["num_ref"]
        old_tx = res.json()["pey_transaction_id"]

        # B3: webhook con $0.01 para orden de $100.00 -> 422 y NO premia
        bad_payload = {
            "id": "evt_bad_amount",
            "type": "codi.pn.payment_received",
            "amount": 0.01,
            "transactionId": old_tx,
            "datePaid": int(time.time()),
            "metadata": {"order_ref": num_ref},
        }
        raw_bad, hdr_bad = _sign_webhook(bad_payload)
        w_bad = client.post("/webhooks/pey", content=raw_bad, headers=hdr_bad)
        assert w_bad.status_code == 422

        orden_check = session.exec(select(Orden).where(Orden.num_ref == num_ref)).first()
        assert orden_check is not None
        assert orden_check.estado == EstadoOrden.PENDING.value

        # Expirar y reenviar orden (N3)
        assert client.post(f"/api/ordenes/{num_ref}/expirar", headers=headers).status_code == 200
        assert ws.receive_json()["evento"] == "ORDEN_EXPIRADA"
        reissued = client.post(f"/api/ordenes/{num_ref}/reenviar", headers=headers)
        assert reissued.status_code == 200
        assert ws.receive_json()["evento"] == "ORDEN_REEMITIDA"
        new_tx = reissued.json()["nuevo_pey_transaction_id"]
        assert new_tx != old_tx

        # Pago 1 con monto exacto $100.00 (incluye clabe/trackingKey en payload de Pey)
        good_payload = {
            "id": "evt_ok_1",
            "type": "codi.pn.payment_received",
            "amount": 100.00,
            "transactionId": new_tx,
            "datePaid": int(time.time()),
            "metadata": {
                "clabe": "012180001234567890",
                "trackingKey": "TRACK-SECRET-999",
                "externalMetadata": {"order_ref": num_ref},
            },
        }
        raw_ok, hdr_ok = _sign_webhook(good_payload)
        w1 = client.post("/webhooks/pey", content=raw_ok, headers=hdr_ok)
        assert w1.status_code == 200

        ws_event = ws.receive_json()
        assert ws_event["evento"] == "PAGO_CONFIRMADO"
        # B7: no filtra raw_audit_payload, clabe ni trackingKey, y enmascara teléfono
        ws_dump = json.dumps(ws_event)
        assert "raw_audit_payload" not in ws_event["data"]
        assert "012180001234567890" not in ws_dump
        assert "TRACK-SECRET-999" not in ws_dump
        assert "7221234567" not in ws_dump
        assert ws_event["data"]["telefono_masked"] == "******4567"
        assert ws_event["data"]["nuevo_cupon"].startswith("WIN-")

        # B4 + N3: llega segundo webhook con la transacción vieja (old_tx) o un tx diferente
        dup_payload = {
            "id": "evt_dup_old_tx",
            "type": "codi.pn.payment_received",
            "amount": 100.00,
            "transactionId": old_tx,
            "datePaid": int(time.time()),
            "metadata": {"order_ref": num_ref},
        }
        raw_dup, hdr_dup = _sign_webhook(dup_payload)
        w2 = client.post("/webhooks/pey", content=raw_dup, headers=hdr_dup)
        assert w2.status_code == 200
        assert w2.json()["detail"] == "already_rewarded_double_payment_alert"

        ws_alert = ws.receive_json()
        assert ws_alert["evento"] == "DOBLE_COBRO_DETECTADO"
        assert ws_alert["data"]["num_ref"] == num_ref

    # Verificar que solo existe 1 asiento en ledger_puntos y doble_cobro_detectado=True
    ledgers = session.exec(
        select(LedgerPuntos).where(LedgerPuntos.orden_id == orden_check.id)
    ).all()
    assert len(ledgers) == 1
    session.refresh(orden_check)
    assert orden_check.doble_cobro_detectado is True

    # Riesgo #3: webhook para orden inexistente responde 200 (no 404)
    missing_payload = {
        "id": "evt_missing",
        "type": "codi.pn.payment_received",
        "amount": 50.0,
        "transactionId": "tx_desconocida_999",
        "metadata": {"order_ref": "REF-INEXISTENTE"},
    }
    raw_miss, hdr_miss = _sign_webhook(missing_payload)
    w_miss = client.post("/webhooks/pey", content=raw_miss, headers=hdr_miss)
    assert w_miss.status_code == 200
    assert w_miss.json()["detail"] == "order_not_found"


def test_b8_validacion_regla_json_y_bloqueo_cambio_programa(
    client: TestClient, session: Session
) -> None:
    admin_token = _login(client, "admin", "AdminPass123!")
    headers = _auth_headers(admin_token)

    # B8 + símbolo '+' en los 4 módulos -> 422
    bad_configs = [
        {"modo_lealtad": "VISITS", "regla_json": {"visitas_meta": "abc"}},
        {"modo_lealtad": "VISITS", "regla_json": {"visitas_meta": "+5"}},
        {"modo_lealtad": "POINTS", "regla_json": {"porcentaje_cashback": "+0.10"}},
        {"modo_lealtad": "SPEND_GOAL", "regla_json": {"meta_mxn": "+500"}},
        {"modo_lealtad": "MEMBERSHIP", "regla_json": {"umbral_plata": 5, "umbral_oro": 3}},
        # Periodo de bloqueo fuera de rango (mínimo 30, máximo 365 días)
        {
            "modo_lealtad": "POINTS",
            "regla_json": {"porcentaje_cashback": 0.10},
            "periodo_bloqueo_dias": 15,
        },
        {
            "modo_lealtad": "POINTS",
            "regla_json": {"porcentaje_cashback": 0.10},
            "periodo_bloqueo_dias": 400,
        },
    ]
    for cfg in bad_configs:
        res = client.put("/api/negocio/config", headers=headers, json=cfg)
        assert res.status_code == 422, f"Debió rechazar config {cfg}"

    # Primer cambio válido: activa bloqueo de 60 días
    ok1 = client.put(
        "/api/negocio/config",
        headers=headers,
        json={
            "modo_lealtad": "POINTS",
            "regla_json": {"porcentaje_cashback": 0.10},
            "periodo_bloqueo_dias": 60,
        },
    )
    assert ok1.status_code == 200
    assert ok1.json()["bloqueado_hasta"] is not None

    # En producción (P-07), un segundo cambio de modo antes de cumplirse el bloqueo -> 409 Conflict
    prod_settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="production",
        pey_mode="mock",
        pey_webhook_secret="whsec_c2VjcmV0b19yZWFsX3BhcmFfcHJ1ZWJhc18yMDI2MTIzNA==",
        jwt_secret_key=get_settings().jwt_secret_key,
        seed_admin_password="ProdAdminSecure2026!",
        seed_cajero_password="ProdCajeroSecure2026!",
    )
    app.dependency_overrides[get_settings] = lambda: prod_settings
    try:
        blocked = client.put(
            "/api/negocio/config",
            headers=headers,
            json={
                "modo_lealtad": "VISITS",
                "regla_json": {"visitas_meta": 20, "monto_minimo_ticket": 50.0},
                "periodo_bloqueo_dias": 30,
            },
        )
        assert blocked.status_code == 409
    finally:
        app.dependency_overrides.pop(get_settings, None)

    # Una vez vencido el bloqueo, permite cambiar nuevamente
    negocio = session.get(NegocioConfig, 1)
    assert negocio is not None
    negocio.bloqueado_hasta = datetime.now(UTC) - timedelta(days=1)
    session.add(negocio)
    session.commit()

    ok2 = client.put(
        "/api/negocio/config",
        headers=headers,
        json={
            "modo_lealtad": "SPEND_GOAL",
            "regla_json": {"meta_mxn": 200.0, "premio_descripcion": "Bono de 50 MXN"},
            "periodo_bloqueo_dias": 30,
        },
    )
    assert ok2.status_code == 200


def test_b11_no_reintenta_tras_timeout_y_marca_failed(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    cajero_token = _login(client, "cajero", "CajeroPass123!")
    headers = _auth_headers(cajero_token)

    cfg_live = Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="development",
        pey_mode="live",
        pey_api_key_live="sk_live_test_timeout_key",
        pey_webhook_secret="whsec_c2VjcmV0b19yZWFsX3BhcmFfcHJ1ZWJhc18yMDI2MTIzNA==",
        jwt_secret_key="e" * 40,
    )
    mock_http_post = AsyncMock(side_effect=httpx.ReadTimeout("timeout simulado"))
    mock_async_client = AsyncMock()
    mock_async_client.post = mock_http_post

    monkeypatch.setattr(pey_client, "_settings", cfg_live)
    monkeypatch.setattr(pey_client, "_client", mock_async_client)

    res = client.post(
        "/api/ordenes/cobrar",
        headers=headers,
        json={
            "telefono": "7221234567",
            "monto_mxn": 50.0,
            "canal": "PN",
            "concepto": "Americano",
            "confirmado": True,
        },
    )
    assert res.status_code == 504
    # B11: exactamente 1 envío (sin 3 reintentos)
    assert mock_http_post.await_count == 1

    # Riesgo #7: la orden queda en FAILED (no EXPIRED)
    ultima = session.exec(select(Orden).order_by(Orden.id.desc())).first()  # type: ignore[union-attr]
    assert ultima is not None
    assert ultima.estado == EstadoOrden.FAILED.value


def test_b13_canje_atomico_por_codigo_clientes_y_nombre_actualizable(
    client: TestClient, session: Session
) -> None:
    cajero_token = _login(client, "cajero", "CajeroPass123!")
    headers = _auth_headers(cajero_token)

    # Cambiar nombre de cliente existente (Mauricio -> Mauricio Actualizado) al cobrar
    r_cobro = client.post(
        "/api/ordenes/cobrar",
        headers=headers,
        json={
            "telefono": "7221234567",
            "monto_mxn": 65.0,
            "canal": "PN",
            "concepto": "Latte",
            "nombre_cliente": "Mauricio Actualizado",
            "confirmado": True,
        },
    )
    assert r_cobro.status_code == 201

    # Listado de clientes con búsqueda
    r_list = client.get("/api/clientes?q=Actualizado", headers=headers)
    assert r_list.status_code == 200
    assert len(r_list.json()) == 1
    assert r_list.json()[0]["nombre"] == "Mauricio Actualizado"

    # Crear cupón y canjear por body con minúsculas/espacios (normalización + atomicidad)
    mauricio = session.exec(select(Cliente).where(Cliente.telefono == "7221234567")).first()
    assert mauricio is not None
    cupon = RecompensasCanjeadas(
        cliente_id=mauricio.id,  # type: ignore[arg-type]
        codigo_cupon="WIN-ATOM1234",
        descripcion="Bebida Gratis",
        canjeado=False,
    )
    session.add(cupon)
    session.commit()

    # Consultar cupón
    info = client.get("/api/recompensas/win-atom1234", headers=headers)
    assert info.status_code == 200
    assert info.json()["canjeado"] is False

    # Primer canje por código en body -> 200
    c1 = client.post(
        "/api/recompensas/canjear",
        headers=headers,
        json={"codigo_cupon": "  win-atom1234  "},
    )
    assert c1.status_code == 200
    assert c1.json()["canjeado"] is True

    # Segundo canje del mismo cupón -> 409 Conflict
    c2 = client.post("/api/recompensas/WIN-ATOM1234/canjear", headers=headers)
    assert c2.status_code == 409


def test_crm_empresas_afiliadas_y_saldos_aislados_por_comercio(
    client: TestClient, session: Session
) -> None:
    admin_token = _login(client, "admin", "AdminPass123!")
    cajero_token = _login(client, "cajero", "CajeroPass123!")

    # Cajero no puede crear empresas afiliadas -> 403
    assert (
        client.post(
            "/api/crm/empresas-afiliadas",
            headers=_auth_headers(cajero_token),
            json={"nombre": "Tienda X", "descripcion": "Desc"},
        ).status_code
        == 403
    )

    # Admin crea empresa afiliada y recompensa nivel PLATA de 15 puntos
    emp = client.post(
        "/api/crm/empresas-afiliadas",
        headers=_auth_headers(admin_token),
        json={
            "nombre": "Cine Reforma",
            "giro": "Entretenimiento",
            "descripcion": "Cine afiliado",
            "contacto": "alianzas@cinereforma.mx",
        },
    )
    assert emp.status_code == 201
    emp_id = emp.json()["id"]

    rec = client.post(
        "/api/crm/recompensas-afiliadas",
        headers=_auth_headers(admin_token),
        json={
            "empresa_id": emp_id,
            "titulo": "2x1 Boletos",
            "descripcion": "Lunes a jueves",
            "nivel_minimo": "PLATA",
            "puntos_costo": 15.0,
        },
    )
    assert rec.status_code == 201
    rec_id = rec.json()["id"]

    # Mauricio es BRONCE -> no cumple nivel PLATA -> 403
    deny = client.post(
        f"/api/crm/recompensas-afiliadas/{rec_id}/emitir",
        headers=_auth_headers(cajero_token),
        json={"telefono": "7221234567"},
    )
    assert deny.status_code == 403

    # Subir saldo de Mauricio en comercio 1 a PLATA con 40 puntos y aislar comercio 2
    mauricio = session.exec(select(Cliente).where(Cliente.telefono == "7221234567")).first()
    assert mauricio is not None
    negocio2 = NegocioConfig(
        id=2,
        nombre_negocio="Segundo Comercio",
        modo_lealtad=ModoLealtad.POINTS.value,
        regla_json={"porcentaje_cashback": 0.10},
        activo=True,
    )
    session.add(negocio2)
    saldo1 = session.exec(
        select(ClienteNegocioSaldo).where(
            ClienteNegocioSaldo.cliente_id == mauricio.id,
            ClienteNegocioSaldo.negocio_id == 1,
        )
    ).first()
    if saldo1 is None:
        saldo1 = ClienteNegocioSaldo(
            cliente_id=mauricio.id,  # type: ignore[arg-type]
            negocio_id=1,
            puntos_saldo=Decimal("40.00"),
            nivel_vip=NivelVIP.PLATA.value,
        )
    else:
        saldo1.puntos_saldo = Decimal("40.00")
        saldo1.nivel_vip = NivelVIP.PLATA.value
    saldo2 = ClienteNegocioSaldo(
        cliente_id=mauricio.id,  # type: ignore[arg-type]
        negocio_id=2,
        puntos_saldo=Decimal("5.00"),
        nivel_vip=NivelVIP.BRONCE.value,
    )
    session.add(saldo1)
    session.add(saldo2)
    session.commit()

    # Emisión exitosa en comercio 1: descuenta 15 puntos de comercio 1 sin tocar comercio 2
    ok_emit = client.post(
        f"/api/crm/recompensas-afiliadas/{rec_id}/emitir",
        headers=_auth_headers(cajero_token),
        json={"telefono": "7221234567"},
    )
    assert ok_emit.status_code == 201
    body = ok_emit.json()
    assert body["codigo_cupon"].startswith("AFIL-")
    assert body["puntos_saldo_restante"] == 25.0

    session.refresh(saldo2)
    assert saldo2.puntos_saldo == Decimal("5.00")


def test_b9_dev_console_sin_xss_y_riesgo4_pey_sin_id(client: TestClient) -> None:
    static_dir = Path(__file__).resolve().parent.parent / "app" / "static"
    design_system = (static_dir / "assets" / "js" / "design-system.js").read_text(
        encoding="utf-8"
    )
    assert "function escapeHtml(" in design_system

    # P-03: el frontend se sirve desde FastAPI (/ y /assets/*)
    assert client.get("/").status_code == 200
    assert client.get("/assets/js/design-system.js").status_code == 200
    assert client.get("/assets/css/tokens.css").status_code == 200

    # Riesgo #4: PeyClient falla si respuesta real no contiene transactionId
    with pytest.raises(PeyAPIError):
        PeyClient._extract_transaction_id({"status": "ok"})


def test_mysql_y_postgres_url_normalization_y_ddl_compatible() -> None:
    from sqlalchemy.dialects import mysql
    from sqlalchemy.schema import CreateTable

    from app.database import _build_engine, normalize_database_url

    assert normalize_database_url("mysql://u:p@host:3306/db") == "mysql+pymysql://u:p@host:3306/db"
    assert normalize_database_url("postgres://u:p@host:5432/db") == "postgresql://u:p@host:5432/db"
    eng = _build_engine("mysql://u:p@host:3306/db")
    assert eng.dialect.name == "mysql"

    for table in SQLModel.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=mysql.dialect()))
        assert "CREATE TABLE" in ddl


def test_p02_p04_p06_p08_p11_p12_seguridad_multicomercio_y_contratos(
    client: TestClient, session: Session
) -> None:
    admin_token = _login(client, "admin", "AdminPass123!")
    headers = _auth_headers(admin_token)

    # P-02: bloquear registro público con teléfono de cliente existente (7221234567)
    r_hijack = client.post(
        "/api/auth/registro",
        json={
            "username": "ladron_puntos",
            "nombre": "Atacante",
            "password": "Password123!",
            "telefono": "7221234567",
        },
    )
    assert r_hijack.status_code == 403

    # P-12: logo_url malicioso rechazado (422) y teléfono con prefijo 52 normalizado
    r_bad_logo = client.put(
        "/api/negocio/config",
        headers=headers,
        json={
            "modo_lealtad": "VISITS",
            "regla_json": {
                "visitas_meta": 5,
                "monto_minimo_ticket": 1.0,
                "premio_descripcion": "Cafe",
            },
            "logo_url": "javascript:alert(1)",
        },
    )
    assert r_bad_logo.status_code == 422

    # P-06 + P-07: guardar vigencia_dias, limite_recompensas_mes y condiciones_canje
    r_cfg = client.put(
        "/api/negocio/config",
        headers=headers,
        json={
            "modo_lealtad": "VISITS",
            "regla_json": {
                "visitas_meta": 5,
                "monto_minimo_ticket": 1.0,
                "premio_descripcion": "Cafe Gratis",
                "vigencia_dias": 15,
                "limite_recompensas_mes": 2,
                "condiciones_canje": "Válido en mostrador",
            },
            "logo_url": "https://hackathon.atomsdemo.com/assets/img/logo.png",
        },
    )
    assert r_cfg.status_code == 200
    assert r_cfg.json()["regla_json"]["vigencia_dias"] == 15
    assert r_cfg.json()["regla_json"]["limite_recompensas_mes"] == 2
    assert r_cfg.json()["regla_json"]["condiciones_canje"] == "Válido en mostrador"

    # P-08 + P-12: cobrar con prefijo 52 + expiracion_segundos -> devuelve expira_en
    r_charge = client.post(
        "/api/ordenes/cobrar",
        headers=headers,
        json={
            "telefono": "527221234567",
            "monto_mxn": 50.0,
            "canal": "QR",
            "concepto": "Latte Test",
            "expiracion_segundos": 900,
            "confirmado": True,
        },
    )
    assert r_charge.status_code == 201
    ch_data = r_charge.json()
    assert ch_data["expira_en"] is not None

    # P-04: comercio 2 no puede listar ni expirar orden del comercio 1
    neg2 = NegocioConfig(id=2, nombre_negocio="Otro Cafe", modo_lealtad="VISITS", regla_json={})
    usr2 = Usuario(
        username="cajero2",
        nombre="Cajero Dos",
        password_hash=hash_password("Cajero2Pass!"),
        rol=RolUsuario.CAJERO.value,
        negocio_id=2,
        activo=True,
    )
    session.add(neg2)
    session.add(usr2)
    session.commit()
    cajero2_token = _login(client, "cajero2", "Cajero2Pass!")
    assert client.get("/api/ordenes", headers=_auth_headers(cajero2_token)).json() == []
    assert (
        client.post(
            f"/api/ordenes/{ch_data['num_ref']}/expirar",
            headers=_auth_headers(cajero2_token),
        ).status_code
        == 404
    )

    # P-11: GET /api/auditoria y cupones_historial responden 200
    r_aud = client.get("/api/auditoria", headers=headers)
    assert r_aud.status_code == 200
    assert len(r_aud.json()) >= 1
    r_cli = client.get("/api/clientes/7221234567", headers=headers)
    assert r_cli.status_code == 200
    assert "cupones_historial" in r_cli.json()
