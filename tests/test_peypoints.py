import json
import time
import uuid
from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select
from standardwebhooks.webhooks import Webhook

from app.config import Settings, get_settings
from app.database import get_session
from app.main import app
from app.models import (
    Cliente,
    LedgerPuntos,
    ModoLealtad,
    NegocioConfig,
    Orden,
    RecompensasCanjeadas,
)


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
        )
        cliente = Cliente(
            telefono="7221234567",
            nombre="Mauricio Martínez",
            visitas_acumuladas=4,
        )
        session.add(negocio)
        session.add(cliente)
        session.commit()
        yield session


@pytest.fixture(name="client")
def client_fixture(session: Session) -> Generator[TestClient, None, None]:
    def get_session_override() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_session] = get_session_override
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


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
    assert body["negocios_configurados"] == 1


def test_cobrar_pn_y_qr_crea_orden_y_cliente_nuevo(client: TestClient, session: Session) -> None:
    # Cliente nuevo (Ander) con QR
    res_qr = client.post(
        "/api/ordenes/cobrar",
        json={
            "telefono": "5511223344",
            "monto_mxn": 65.0,
            "canal": "QR",
            "concepto": "Latte Sin Culpa",
            "nombre_cliente": "Ander González",
        },
    )
    assert res_qr.status_code == 201
    data_qr = res_qr.json()
    assert data_qr["estado"] == "PENDING"
    assert data_qr["canal"] == "QR"
    assert data_qr["qr_data"] is not None
    assert data_qr["pey_transaction_id"].startswith("pey_tx_")

    ander = session.exec(select(Cliente).where(Cliente.telefono == "5511223344")).first()
    assert ander is not None
    assert ander.nombre == "Ander González"

    # Cliente existente (Mauricio) con PN
    res_pn = client.post(
        "/api/ordenes/cobrar",
        json={
            "telefono": "7221234567",
            "monto_mxn": 0.01,
            "canal": "PN",
            "concepto": "Test Token",
        },
    )
    assert res_pn.status_code == 201
    data_pn = res_pn.json()
    assert data_pn["canal"] == "PN"
    assert data_pn["qr_data"] is None


def test_webhook_rechaza_cabeceras_firma_y_replay(client: TestClient) -> None:
    payload = {"type": "codi.pn.payment_received", "transactionId": "tx_fake", "amount": 10.0}
    raw = json.dumps(payload).encode("utf-8")

    # 1. Sin cabeceras
    r1 = client.post("/webhooks/pey", content=raw)
    assert r1.status_code == 400

    # 2. Firma alterada
    _, headers_bad = _sign_webhook(payload)
    headers_bad["webhook-signature"] = "v1,aW52YWxpZF9zaWduYXR1cmU="
    r2 = client.post("/webhooks/pey", content=raw, headers=headers_bad)
    assert r2.status_code == 401

    # 3. Replay attack (timestamp viejo > 300s)
    old_ts = int(time.time()) - 600
    raw_old, headers_old = _sign_webhook(payload, timestamp=old_ts)
    r3 = client.post("/webhooks/pey", content=raw_old, headers=headers_old)
    assert r3.status_code == 401


def test_webhook_visitas_idempotencia_y_websocket_broadcast(
    client: TestClient, session: Session
) -> None:
    with client.websocket_connect("/ws/tablero") as ws:
        hello = ws.receive_json()
        assert hello["evento"] == "CONEXION_ESTABLECIDA"

        # Crear orden de $0.01 para Mauricio (tiene 4/5 visitas)
        res = client.post(
            "/api/ordenes/cobrar",
            json={
                "telefono": "7221234567",
                "monto_mxn": 0.01,
                "canal": "PN",
                "concepto": "Test Token",
            },
        )
        assert res.status_code == 201
        orden_data = res.json()
        tx_id = orden_data["pey_transaction_id"]
        num_ref = orden_data["num_ref"]

        webhook_payload = {
            "id": "evt_test_001",
            "type": "codi.pn.payment_received",
            "amount": 0.01,
            "transactionId": tx_id,
            "datePaid": int(time.time()),
            "metadata": {"order_ref": num_ref},
        }
        raw_body, headers = _sign_webhook(webhook_payload)

        # Primera entrega de webhook: procesa recompensa y emite WS
        w1 = client.post("/webhooks/pey", content=raw_body, headers=headers)
        assert w1.status_code == 200
        assert w1.json() == {"received": True, "idempotent_processed": True, "detail": None}

        ws_event = ws.receive_json()
        assert ws_event["evento"] == "PAGO_CONFIRMADO"
        assert ws_event["data"]["num_ref"] == num_ref
        assert ws_event["data"]["estado"] == "REWARDED"
        assert ws_event["data"]["nuevo_cupon"].startswith("WIN-")

        # Reenvío duplicado del mismo webhook: idempotente absoluto
        w2 = client.post("/webhooks/pey", content=raw_body, headers=headers)
        assert w2.status_code == 200

    ledger_entries = session.exec(
        select(LedgerPuntos).where(LedgerPuntos.pey_transaction_id == tx_id)
    ).all()
    assert len(ledger_entries) == 1

    cupones = session.exec(select(RecompensasCanjeadas)).all()
    assert len(cupones) == 1

    mauricio = session.exec(select(Cliente).where(Cliente.telefono == "7221234567")).first()
    assert mauricio is not None
    # Al llegar a 5/5 se emite cupón y reinicia a 0 (el duplicado NO sumó visita extra)
    assert mauricio.visitas_acumuladas == 0

    orden = session.exec(select(Orden).where(Orden.num_ref == num_ref)).first()
    assert orden is not None
    assert orden.notification_sent is True

    # Verificar expediente del cliente y canje del cupón
    exp = client.get("/api/clientes/7221234567")
    assert exp.status_code == 200
    assert len(exp.json()["cupones_activos"]) == 1

    codigo = exp.json()["cupones_activos"][0]["codigo_cupon"]
    canje = client.post(f"/api/recompensas/{codigo}/canjear")
    assert canje.status_code == 200
    assert canje.json()["canjeado"] is True


def test_estrategias_points_spend_goal_y_membership(
    client: TestClient, session: Session
) -> None:
    # 1. Modo POINTS
    cfg_points = client.put(
        "/api/negocio/config",
        json={"modo_lealtad": "POINTS", "regla_json": {"porcentaje_cashback": 0.10}},
    )
    assert cfg_points.status_code == 200

    r1 = client.post(
        "/api/ordenes/cobrar",
        json={"telefono": "7221234567", "monto_mxn": 100.0, "canal": "PN", "concepto": "Café"},
    ).json()
    sim1 = client.post(f"/api/dev/simular-pago/{r1['num_ref']}")
    assert sim1.status_code == 200

    mauricio = session.exec(select(Cliente).where(Cliente.telefono == "7221234567")).first()
    assert mauricio is not None
    assert mauricio.puntos_saldo == 10.0

    # 2. Modo SPEND_GOAL (meta $150 -> pago de $200 deja $50 excedente y emite cupón SPEND-)
    client.put(
        "/api/negocio/config",
        json={
            "modo_lealtad": "SPEND_GOAL",
            "regla_json": {"meta_mxn": 150.0, "premio_descripcion": "Bono $50"},
        },
    )
    r2 = client.post(
        "/api/ordenes/cobrar",
        json={"telefono": "7221234567", "monto_mxn": 200.0, "canal": "QR", "concepto": "Combo"},
    ).json()
    client.post(f"/api/dev/simular-pago/{r2['num_ref']}")
    session.refresh(mauricio)
    assert mauricio.gasto_acumulado_mxn == 50.0
    spend_cupon = session.exec(
        select(RecompensasCanjeadas).where(RecompensasCanjeadas.codigo_cupon.startswith("SPEND-"))  # type: ignore[union-attr]
    ).first()
    assert spend_cupon is not None

    # 3. Modo MEMBERSHIP (con umbral plata=3, ya tiene 2 órdenes previas -> la 3ra sube a PLATA)
    client.put(
        "/api/negocio/config",
        json={"modo_lealtad": "MEMBERSHIP", "regla_json": {"umbral_plata": 3, "umbral_oro": 5}},
    )
    r3 = client.post(
        "/api/ordenes/cobrar",
        json={"telefono": "7221234567", "monto_mxn": 50.0, "canal": "PN", "concepto": "Latte"},
    ).json()
    client.post(f"/api/dev/simular-pago/{r3['num_ref']}")
    session.refresh(mauricio)
    assert mauricio.nivel_vip == "PLATA"


def test_reenviar_orden_expirada(client: TestClient) -> None:
    r = client.post(
        "/api/ordenes/cobrar",
        json={"telefono": "7221234567", "monto_mxn": 45.0, "canal": "PN", "concepto": "Americano"},
    ).json()
    num_ref = r["num_ref"]
    old_tx = r["pey_transaction_id"]

    # Intentar reenviar cuando aún está PENDING -> 409 Conflict
    conflict = client.post(f"/api/ordenes/{num_ref}/reenviar")
    assert conflict.status_code == 409

    # Expirar orden y reenviar -> 200 OK con nuevo pey_transaction_id
    exp = client.post(f"/api/ordenes/{num_ref}/expirar")
    assert exp.status_code == 200
    assert exp.json()["estado"] == "EXPIRED"

    reissued = client.post(f"/api/ordenes/{num_ref}/reenviar")
    assert reissued.status_code == 200
    body = reissued.json()
    assert body["status"] == "reissued"
    assert body["estado"] == "PENDING"
    assert body["nuevo_pey_transaction_id"] != old_tx


def test_productos_y_negocio_pausado(client: TestClient, session: Session) -> None:
    productos = client.get("/api/productos")
    assert productos.status_code == 200
    assert len(productos.json()) == 4

    # Pausar programa de lealtad (activo=False): confirma pago sin otorgar sellos
    cfg = client.put(
        "/api/negocio/config",
        json={"modo_lealtad": "VISITS", "regla_json": {"visitas_meta": 5}, "activo": False},
    )
    assert cfg.status_code == 200
    assert cfg.json()["activo"] is False

    orden = client.post(
        "/api/ordenes/cobrar",
        json={"telefono": "7221234567", "monto_mxn": 45.0, "canal": "PN", "concepto": "Americano"},
    ).json()
    sim = client.post(f"/api/dev/simular-pago/{orden['num_ref']}")
    assert sim.status_code == 200

    mauricio = session.exec(select(Cliente).where(Cliente.telefono == "7221234567")).first()
    assert mauricio is not None
    assert mauricio.visitas_acumuladas == 4  # Sin cambios al estar pausado

    ordenes = client.get("/api/ordenes")
    assert ordenes.status_code == 200
    assert ordenes.json()[0]["estado"] == "REWARDED"


def test_webhook_formato_oficial_docs_pey_qr_con_codi_qr_id(
    client: TestClient, session: Session
) -> None:
    res = client.post(
        "/api/ordenes/cobrar",
        json={"telefono": "5511223344", "monto_mxn": 150.0, "canal": "QR", "concepto": "Combo"},
    )
    assert res.status_code == 201
    codi_qr_id = res.json()["pey_transaction_id"]
    num_ref = res.json()["num_ref"]

    # En QR, Pey envía codiQrId (el ID del QR) + un transactionId nuevo generado al pagar
    real_pey_tx = "01M3QR8H0RH0XBCKYYD242YXNV"
    payload = {
        "amount": 150,
        "apiKeyId": "01M3QMMR6X9CBVDY1SF3G8QWNW",
        "bankAccountId": "01JBAVWE4NS5TGXHWGMX3KH23Q",
        "codiQrId": codi_qr_id,
        "concept": "Combo",
        "datePaid": int(time.time()),
        "metadata": {
            "clabe": "000000000000000000",
            "bankCode": 40012,
            "accountType": 40,
            "trackingKey": "0192191042",
            "externalMetadata": {"order_ref": num_ref},
        },
        "numRef": "34567",
        "transactionId": real_pey_tx,
        "type": "codi.qr.payment_received",
    }
    raw_body, headers = _sign_webhook(payload)
    res_wh = client.post("/webhooks/pey", content=raw_body, headers=headers)
    assert res_wh.status_code == 200

    orden = session.exec(select(Orden).where(Orden.num_ref == num_ref)).first()
    assert orden is not None
    assert orden.estado == "REWARDED"
    assert orden.pey_transaction_id == real_pey_tx


def test_dev_console_habilitada_y_bloqueada_en_produccion(client: TestClient) -> None:
    res_ok = client.get("/dev-console")
    assert res_ok.status_code == 200
    assert "PeyPoints" in res_ok.text

    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_simulation=False)
    try:
        res_forbidden = client.get("/dev-console")
        assert res_forbidden.status_code == 403
    finally:
        app.dependency_overrides.pop(get_settings, None)


def test_empty_webhook_secret_usa_fallback_seguro_en_settings() -> None:
    cfg = Settings(pey_webhook_secret="   ")
    assert cfg.pey_webhook_secret.startswith("whsec_")
    assert len(cfg.pey_webhook_secret) > 10


def test_mysql_url_normalization_y_ddl_compatible() -> None:
    from sqlalchemy.dialects import mysql
    from sqlalchemy.schema import CreateTable
    from sqlmodel import SQLModel

    from app.database import _build_engine, normalize_database_url

    assert normalize_database_url("mysql://u:p@host:3306/db") == "mysql+pymysql://u:p@host:3306/db"
    eng = _build_engine("mysql://u:p@host:3306/db")
    assert eng.dialect.name == "mysql"

    for table in SQLModel.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=mysql.dialect()))
        assert "CREATE TABLE" in ddl
