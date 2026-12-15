import asyncio
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("peypoints.ws")


class ConnectionManager:
    """Administrador centralizado de conexiones WebSocket aislado por negocio_id."""

    def __init__(self) -> None:
        self._active_connections: dict[WebSocket, int] = {}
        self._lock = asyncio.Lock()

    @property
    def active_count(self) -> int:
        """Número de clientes conectados al tablero."""
        return len(self._active_connections)

    async def connect(self, websocket: WebSocket, negocio_id: int = 1) -> None:
        """Acepta y registra una nueva conexión WebSocket asociada a su comercio."""
        await websocket.accept()
        async with self._lock:
            self._active_connections[websocket] = int(negocio_id)
        logger.info(
            "WebSocket conectado (negocio_id=%s). Clientes activos=%s",
            negocio_id,
            len(self._active_connections),
        )

    async def disconnect(self, websocket: WebSocket) -> None:
        """Elimina una conexión WebSocket del pool activo."""
        async with self._lock:
            self._active_connections.pop(websocket, None)
        logger.info("WebSocket desconectado. Clientes activos=%s", len(self._active_connections))

    async def send_personal_json(self, websocket: WebSocket, payload: dict[str, Any]) -> bool:
        """Envía un mensaje JSON a una conexión específica."""
        try:
            await websocket.send_json(payload)
            return True
        except Exception as exc:
            logger.warning("Fallo al enviar mensaje WebSocket individual: %s", exc)
            await self.disconnect(websocket)
            return False

    async def broadcast_json(
        self,
        payload: dict[str, Any],
        *,
        negocio_id: int | None = None,
    ) -> int:
        """Difunde un evento JSON a los tableros del comercio indicado (o a todos si es None)."""
        async with self._lock:
            connections = [
                ws
                for ws, ws_negocio_id in self._active_connections.items()
                if negocio_id is None or ws_negocio_id == int(negocio_id)
            ]

        if not connections:
            return 0

        sent_count = 0
        stale: list[WebSocket] = []
        for connection in connections:
            try:
                await connection.send_json(payload)
                sent_count += 1
            except Exception as exc:
                logger.warning("Eliminando WebSocket inactivo tras error: %s", exc)
                stale.append(connection)

        if stale:
            async with self._lock:
                for conn in stale:
                    self._active_connections.pop(conn, None)

        return sent_count
