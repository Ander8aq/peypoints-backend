import logging
import uuid
import zlib
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger("peypoints.pey_client")


class PeyAPIError(Exception):
    """Error controlado al comunicarse con la API oficial de Pey."""

    def __init__(self, message: str, status_code: int = 502, detail: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.detail = detail


@dataclass(slots=True)
class PeyChargeResult:
    """Resultado normalizado de una solicitud de cobro CoDi ante Pey."""

    pey_transaction_id: str
    qr_data: str | None
    raw_response: dict[str, Any]
    mocked: bool = False


class PeyClient:
    """Cliente HTTP asíncrono sin reintentos riesgosos ni fallback silencioso a mock."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: httpx.AsyncClient | None = None

    async def startup(self) -> None:
        """Inicializa el pool persistente de conexiones HTTP."""
        if self._client is None:
            self._client = httpx.AsyncClient(
                base_url=self._settings.pey_base_url.rstrip("/"),
                timeout=httpx.Timeout(15.0, connect=5.0),
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
                headers={"Accept": "application/json", "Content-Type": "application/json"},
            )

    async def shutdown(self) -> None:
        """Cierra ordenadamente el pool HTTP."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def _is_mock_mode(self) -> bool:
        """Retorna True únicamente cuando PEY_MODE es 'mock' (B12: sin fallback silencioso)."""
        return self._settings.pey_mode == "mock"

    @staticmethod
    def _numeric_codi_ref(order_ref: str) -> str:
        """Genera una referencia numérica determinista de 7 dígitos compatible con Banxico CoDi."""
        checksum = zlib.crc32(order_ref.encode("utf-8")) % 10_000_000
        return f"{checksum:07d}"

    async def _post_charge(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        order_ref: str,
    ) -> dict[str, Any]:
        """Envía un único POST no-idempotente a Pey (B11: sin reintentos tras timeout)."""
        api_key = self._settings.active_pey_api_key.strip()
        if not api_key or "replace_me" in api_key.lower() or "example" in api_key.lower():
            raise PeyAPIError(
                message=(
                    f"API Key de Pey inválida o no configurada para PEY_MODE="
                    f"{self._settings.pey_mode}."
                ),
                status_code=500,
            )

        if self._client is None:
            await self.startup()
        assert self._client is not None

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Idempotency-Key": order_ref,
        }

        try:
            response = await self._client.post(path, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            logger.error("Timeout hacia Pey en %s (sin reintento automático): %s", path, exc)
            raise PeyAPIError(
                message=f"Timeout al conectar con Pey en {path}: {exc}",
                status_code=504,
            ) from exc
        except httpx.TransportError as exc:
            logger.error("Error de transporte hacia Pey en %s: %s", path, exc)
            raise PeyAPIError(
                message=f"No se pudo conectar con Pey en {path}: {exc}",
                status_code=502,
            ) from exc

        if response.status_code >= 400:
            try:
                err_body: Any = response.json()
            except ValueError:
                err_body = response.text
            raise PeyAPIError(
                message=f"Pey rechazó la solicitud en {path} ({response.status_code}).",
                status_code=502,
                detail=err_body,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise PeyAPIError(
                message=f"Respuesta no JSON recibida de Pey en {path}.",
                status_code=502,
            ) from exc

        return data if isinstance(data, dict) else {"data": data}

    @staticmethod
    def _extract_transaction_id(data: dict[str, Any]) -> str:
        """Extrae el ID de transacción real de Pey; falla si no existe (Riesgo #4)."""
        raw_nested = data.get("data")
        nested: dict[str, Any] = raw_nested if isinstance(raw_nested, dict) else {}
        tx_id = (
            data.get("transactionId")
            or data.get("transaction_id")
            or data.get("pey_transaction_id")
            or data.get("codiQrId")
            or data.get("codiPnId")
            or data.get("folioCodi")
            or data.get("id")
            or nested.get("transactionId")
            or nested.get("codiQrId")
            or nested.get("codiPnId")
            or nested.get("id")
        )
        if not tx_id:
            raise PeyAPIError(
                message="Pey no devolvió un identificador de transacción válido.",
                status_code=502,
                detail=data,
            )
        return str(tx_id)

    @staticmethod
    def _extract_qr_data(data: dict[str, Any]) -> str | None:
        raw_nested = data.get("data")
        nested: dict[str, Any] = raw_nested if isinstance(raw_nested, dict) else {}
        qr = (
            data.get("qrImage")
            or data.get("image")
            or nested.get("qrImage")
            or nested.get("image")
            or data.get("qrCode")
            or data.get("qr_code")
            or data.get("qrData")
            or data.get("qr_data")
            or data.get("qr")
            or data.get("cadenaQr")
            or data.get("cadenaInformacion")
            or data.get("qrString")
            or nested.get("qrCode")
            or nested.get("qr_code")
            or nested.get("qrData")
            or nested.get("qr_data")
            or nested.get("cadenaQr")
            or nested.get("qrString")
        )
        if not qr:
            return None
        qr_str = str(qr).strip()
        if qr_str.startswith("iVBOR"):
            return f"data:image/png;base64,{qr_str}"
        return qr_str

    async def create_push_notification(
        self,
        *,
        phone_number: str,
        amount_mxn: Decimal | float,
        concept: str,
        order_ref: str,
        expiration_seconds: int | None = None,
    ) -> PeyChargeResult:
        """Emite una solicitud de cobro Push CoDi (/codi/pn)."""
        amount_float = float(round(Decimal(str(amount_mxn)), 2))
        if self._is_mock_mode():
            tx_id = f"pey_tx_{uuid.uuid4().hex[:12]}"
            logger.info(
                "[PEY MOCK] /codi/pn phone=%s amount=%s tx=%s",
                phone_number,
                amount_float,
                tx_id,
            )
            return PeyChargeResult(
                pey_transaction_id=tx_id,
                qr_data=None,
                raw_response={
                    "mock": True,
                    "channel": "PN",
                    "transactionId": tx_id,
                    "phoneNumber": phone_number,
                    "amount": amount_float,
                    "concept": concept,
                    "orderRef": order_ref,
                },
                mocked=True,
            )

        exp_val = max(360, int(expiration_seconds or self._settings.pey_default_expiration_seconds))
        payload: dict[str, Any] = {
            "amount": amount_float,
            "phoneNumber": phone_number,
            "concept": concept[:40],
            "expiration": exp_val,
            "numRef": self._numeric_codi_ref(order_ref),
            "metadata": {"order_ref": order_ref},
        }
        if self._settings.pey_bank_account_id:
            payload["bankAccountId"] = self._settings.pey_bank_account_id

        data = await self._post_charge("/codi/pn", payload, order_ref=order_ref)
        return PeyChargeResult(
            pey_transaction_id=self._extract_transaction_id(data),
            qr_data=None,
            raw_response=data,
            mocked=False,
        )

    async def create_qr_charge(
        self,
        *,
        amount_mxn: Decimal | float,
        concept: str,
        order_ref: str,
        expiration_seconds: int | None = None,
    ) -> PeyChargeResult:
        """Genera un código QR dinámico CoDi (/codi/qr)."""
        amount_float = float(round(Decimal(str(amount_mxn)), 2))
        if self._is_mock_mode():
            tx_id = f"pey_tx_{uuid.uuid4().hex[:12]}"
            codi_ref = self._numeric_codi_ref(order_ref)
            mock_qr = (
                f"CODI://PEYPOINTS?tx={tx_id}&ref={codi_ref}&amount={amount_float:.2f}"
                f"&concept={concept[:20]}"
            )
            logger.info("[PEY MOCK] /codi/qr amount=%s tx=%s", amount_float, tx_id)
            return PeyChargeResult(
                pey_transaction_id=tx_id,
                qr_data=mock_qr,
                raw_response={
                    "mock": True,
                    "channel": "QR",
                    "transactionId": tx_id,
                    "qrCode": mock_qr,
                    "amount": amount_float,
                    "concept": concept,
                    "orderRef": order_ref,
                },
                mocked=True,
            )

        exp_val = max(360, int(expiration_seconds or self._settings.pey_default_expiration_seconds))
        payload: dict[str, Any] = {
            "amount": amount_float,
            "concept": concept[:40],
            "expiration": exp_val,
            "numRef": self._numeric_codi_ref(order_ref),
            "metadata": {"order_ref": order_ref},
            "generateImage": True,
        }
        if self._settings.pey_bank_account_id:
            payload["bankAccountId"] = self._settings.pey_bank_account_id

        data = await self._post_charge("/codi/qr", payload, order_ref=order_ref)
        qr_data = self._extract_qr_data(data)
        if not qr_data:
            raise PeyAPIError(
                message="Pey no devolvió datos QR válidos para el cobro.",
                status_code=502,
                detail=data,
            )
        return PeyChargeResult(
            pey_transaction_id=self._extract_transaction_id(data),
            qr_data=qr_data,
            raw_response=data,
            mocked=False,
        )
