import asyncio
import logging
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger("peypoints.ws")


class ConnectionManager:
    """Administrador centralizado de conexiones WebSocket para emisión reactiva."""

    def __init__(self) -> None:
        self._active_connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    @property
    def active_count(self) -> int:
        """Número de clientes conectados al tablero."""
        return len(self._active_connections)

    async def connect(self, websocket: WebSocket) -> None:
        """Acepta y registra una nueva conexión WebSocket."""
        await websocket.accept()
        async with self._lock:
            self._active_connections.add(websocket)
        logger.info("WebSocket conectado. Clientes activos=%s", len(self._active_connections))

    async def disconnect(self, websocket: WebSocket) -> None:
        """Elimina una conexión WebSocket del pool activo."""
        async with self._lock:
            self._active_connections.discard(websocket)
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

    async def broadcast_json(self, payload: dict[str, Any]) -> int:
        """Difunde un evento JSON a todos los tableros conectados; retorna envíos exitosos."""
        async with self._lock:
            connections = list(self._active_connections)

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
                    self._active_connections.discard(conn)

        return sent_count
