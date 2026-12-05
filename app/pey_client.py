import asyncio
import logging
import uuid
import zlib
from dataclasses import dataclass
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
    """Cliente HTTP asíncrono con pool de conexiones y timeouts resilientes para Pey."""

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
        if self._settings.pey_mode == "mock":
            return True
        api_key = self._settings.active_pey_api_key
        return not api_key or api_key.endswith("replace_me")

    @staticmethod
    def _numeric_codi_ref(order_ref: str) -> str:
        """Genera una referencia numérica determinista de 7 dígitos compatible con Banxico CoDi."""
        checksum = zlib.crc32(order_ref.encode("utf-8")) % 10_000_000
        return f"{checksum:07d}"

    async def _post_with_retry(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if self._client is None:
            await self.startup()
        assert self._client is not None

        api_key = self._settings.active_pey_api_key
        headers = {"Authorization": f"Bearer {api_key}"}

        last_exc: Exception | None = None
        for attempt in range(1, 4):
            try:
                response = await self._client.post(path, json=payload, headers=headers)
                if response.status_code >= 500 and attempt < 3:
                    logger.warning(
                        "Pey respondió %s en %s (intento %s/3)",
                        response.status_code,
                        path,
                        attempt,
                    )
                    await asyncio.sleep(0.35 * attempt)
                    continue

                if response.status_code >= 400:
                    try:
                        err_body = response.json()
                    except ValueError:
                        err_body = response.text
                    raise PeyAPIError(
                        message=f"Pey rechazó la solicitud en {path} ({response.status_code}).",
                        status_code=502,
                        detail=err_body,
                    )

                data = response.json()
                return data if isinstance(data, dict) else {"data": data}

            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                logger.warning("Error de red hacia Pey (%s) intento %s/3: %s", path, attempt, exc)
                if attempt < 3:
                    await asyncio.sleep(0.35 * attempt)

        raise PeyAPIError(
            message=f"No se pudo conectar con Pey en {path}: {last_exc}",
            status_code=504,
        )

    @staticmethod
    def _extract_transaction_id(data: dict[str, Any]) -> str:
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
            or nested.get("id")
        )
        if not tx_id:
            return f"pey_tx_{uuid.uuid4().hex[:12]}"
        return str(tx_id)

    @staticmethod
    def _extract_qr_data(data: dict[str, Any]) -> str | None:
        raw_nested = data.get("data")
        nested: dict[str, Any] = raw_nested if isinstance(raw_nested, dict) else {}
        qr = (
            data.get("qrCode")
            or data.get("qr_data")
            or data.get("qr")
            or data.get("cadenaQr")
            or data.get("qrString")
            or data.get("qrImage")
            or data.get("image")
            or nested.get("qrCode")
            or nested.get("qr_data")
            or nested.get("qrImage")
        )
        return str(qr) if qr else None

    async def create_push_notification(
        self,
        *,
        phone_number: str,
        amount_mxn: float,
        concept: str,
        order_ref: str,
        expiration_seconds: int | None = None,
    ) -> PeyChargeResult:
        """Emite una solicitud de cobro Push CoDi (/codi/pn)."""
        if self._is_mock_mode():
            tx_id = f"pey_tx_{uuid.uuid4().hex[:12]}"
            logger.info(
                "[PEY MOCK] /codi/pn phone=%s amount=%s tx=%s",
                phone_number,
                amount_mxn,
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
                    "amount": amount_mxn,
                    "concept": concept,
                    "orderRef": order_ref,
                },
                mocked=True,
            )

        payload: dict[str, Any] = {
            "amount": round(amount_mxn, 2),
            "phoneNumber": phone_number,
            "concept": concept[:40],
            "expiration": expiration_seconds or self._settings.pey_default_expiration_seconds,
            "numRef": self._numeric_codi_ref(order_ref),
            "metadata": {"order_ref": order_ref},
        }
        if self._settings.pey_bank_account_id:
            payload["bankAccountId"] = self._settings.pey_bank_account_id

        data = await self._post_with_retry("/codi/pn", payload)
        return PeyChargeResult(
            pey_transaction_id=self._extract_transaction_id(data),
            qr_data=None,
            raw_response=data,
            mocked=False,
        )

    async def create_qr_charge(
        self,
        *,
        amount_mxn: float,
        concept: str,
        order_ref: str,
        expiration_seconds: int | None = None,
    ) -> PeyChargeResult:
        """Genera un código QR dinámico CoDi (/codi/qr)."""
        if self._is_mock_mode():
            tx_id = f"pey_tx_{uuid.uuid4().hex[:12]}"
            codi_ref = self._numeric_codi_ref(order_ref)
            mock_qr = (
                f"CODI://PEYPOINTS?tx={tx_id}&ref={codi_ref}&amount={amount_mxn:.2f}"
                f"&concept={concept[:20]}"
            )
            logger.info("[PEY MOCK] /codi/qr amount=%s tx=%s", amount_mxn, tx_id)
            return PeyChargeResult(
                pey_transaction_id=tx_id,
                qr_data=mock_qr,
                raw_response={
                    "mock": True,
                    "channel": "QR",
                    "transactionId": tx_id,
                    "qrCode": mock_qr,
                    "amount": amount_mxn,
                    "concept": concept,
                    "orderRef": order_ref,
                },
                mocked=True,
            )

        payload: dict[str, Any] = {
            "amount": round(amount_mxn, 2),
            "concept": concept[:40],
            "expiration": expiration_seconds or self._settings.pey_default_expiration_seconds,
            "numRef": self._numeric_codi_ref(order_ref),
            "metadata": {"order_ref": order_ref},
        }
        if self._settings.pey_bank_account_id:
            payload["bankAccountId"] = self._settings.pey_bank_account_id

        data = await self._post_with_retry("/codi/qr", payload)
        return PeyChargeResult(
            pey_transaction_id=self._extract_transaction_id(data),
            qr_data=self._extract_qr_data(data),
            raw_response=data,
            mocked=False,
        )
