from __future__ import annotations

import asyncio
import logging
import socket
import struct
import threading
from urllib.parse import unquote, urlparse

logger = logging.getLogger(__name__)


def needs_local_socks_bridge(proxy: dict[str, str] | None) -> bool:
    """Chromium cannot authenticate SOCKS5; bridge to a local no-auth SOCKS."""
    if not proxy:
        return False
    server = (proxy.get("server") or "").lower()
    return server.startswith("socks") and bool(proxy.get("username") or proxy.get("password"))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


async def _connect_remote_socks5(
    *,
    proxy_host: str,
    proxy_port: int,
    username: str,
    password: str,
    dest_host: str,
    dest_port: int,
    timeout: float = 30,
) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """SOCKS5 CONNECT that offers ONLY username/password auth (method 0x02).

    Some Telegram/MTProto SOCKS endpoints hang if method 0x00 (no-auth) is
    advertised alongside 0x02 — PySocks/python-socks do that by default.
    """
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(proxy_host, proxy_port),
        timeout=timeout,
    )
    try:
        # Greeting: VER=5, NMETHODS=1, METHOD=0x02 only
        writer.write(b"\x05\x01\x02")
        await writer.drain()
        greeting = await asyncio.wait_for(reader.readexactly(2), timeout=timeout)
        if greeting[0] != 5 or greeting[1] != 0x02:
            raise OSError(f"SOCKS5 auth method rejected: {greeting.hex()}")

        user_b = username.encode("utf-8")
        pass_b = password.encode("utf-8")
        if len(user_b) > 255 or len(pass_b) > 255:
            raise OSError("SOCKS5 username/password too long")
        writer.write(bytes([0x01, len(user_b)]) + user_b + bytes([len(pass_b)]) + pass_b)
        await writer.drain()
        auth = await asyncio.wait_for(reader.readexactly(2), timeout=timeout)
        if auth[0] != 0x01 or auth[1] != 0x00:
            raise OSError(f"SOCKS5 username/password failed: {auth.hex()}")

        host_b = dest_host.encode("utf-8")
        if len(host_b) > 255:
            raise OSError("SOCKS5 destination hostname too long")
        req = b"\x05\x01\x00\x03" + bytes([len(host_b)]) + host_b + struct.pack("!H", dest_port)
        writer.write(req)
        await writer.drain()

        hdr = await asyncio.wait_for(reader.readexactly(4), timeout=timeout)
        if hdr[0] != 5 or hdr[1] != 0:
            raise OSError(f"SOCKS5 CONNECT failed: status={hdr[1]}")
        atyp = hdr[3]
        if atyp == 1:
            await reader.readexactly(4)
        elif atyp == 3:
            ln = (await reader.readexactly(1))[0]
            await reader.readexactly(ln)
        elif atyp == 4:
            await reader.readexactly(16)
        else:
            raise OSError(f"SOCKS5 unknown atyp={atyp}")
        await reader.readexactly(2)  # bound port
        return reader, writer
    except Exception:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        raise


class _LocalSocksBridge:
    """Local unauthenticated SOCKS5 that forwards via authenticated remote SOCKS5."""

    def __init__(
        self,
        *,
        proxy_host: str,
        proxy_port: int,
        username: str,
        password: str,
        port: int,
    ) -> None:
        self.proxy_host = proxy_host
        self.proxy_port = proxy_port
        self.username = username
        self.password = password
        self.port = port
        self._server: asyncio.AbstractServer | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="socks-bridge", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=8):
            self.stop()
            raise RuntimeError("Local SOCKS bridge did not become ready")
        if self._error:
            raise RuntimeError(f"Local SOCKS bridge failed: {self._error}") from self._error

    def stop(self) -> None:
        loop = self._loop
        server = self._server
        if loop and server and loop.is_running():
            fut = asyncio.run_coroutine_threadsafe(self._shutdown(server), loop)
            try:
                fut.result(timeout=3)
            except Exception:
                pass
            loop.call_soon_threadsafe(loop.stop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    def _run(self) -> None:
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            self._server = loop.run_until_complete(
                asyncio.start_server(self._handle, "127.0.0.1", self.port)
            )
            self._ready.set()
            loop.run_forever()
            loop.run_until_complete(loop.shutdown_asyncgens())
            loop.close()
        except BaseException as exc:  # pragma: no cover
            self._error = exc
            self._ready.set()

    async def _shutdown(self, server: asyncio.AbstractServer) -> None:
        server.close()
        await server.wait_closed()

    async def _handle(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        remote_writer = None
        try:
            header = await reader.readexactly(2)
            nmethods = header[1]
            await reader.readexactly(nmethods)
            writer.write(b"\x05\x00")  # no-auth for Chromium
            await writer.drain()

            req = await reader.readexactly(4)
            if req[0] != 5 or req[1] != 1:
                writer.write(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")
                await writer.drain()
                return
            atyp = req[3]
            if atyp == 1:
                raw = await reader.readexactly(4)
                host = socket.inet_ntoa(raw)
            elif atyp == 3:
                length = (await reader.readexactly(1))[0]
                host = (await reader.readexactly(length)).decode("utf-8", "replace")
            elif atyp == 4:
                raw = await reader.readexactly(16)
                host = socket.inet_ntop(socket.AF_INET6, raw)
            else:
                writer.write(b"\x05\x08\x00\x01\x00\x00\x00\x00\x00\x00")
                await writer.drain()
                return
            port = struct.unpack("!H", await reader.readexactly(2))[0]

            remote_reader, remote_writer = await _connect_remote_socks5(
                proxy_host=self.proxy_host,
                proxy_port=self.proxy_port,
                username=self.username,
                password=self.password,
                dest_host=host,
                dest_port=port,
            )
            writer.write(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
            await writer.drain()
            await asyncio.gather(
                _pipe(reader, remote_writer),
                _pipe(remote_reader, writer),
                return_exceptions=True,
            )
        except Exception as exc:
            logger.debug("SOCKS bridge connection failed: %s", exc)
            try:
                writer.write(b"\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00")
                await writer.drain()
            except Exception:
                pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
            if remote_writer is not None:
                try:
                    remote_writer.close()
                    await remote_writer.wait_closed()
                except Exception:
                    pass


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


def start_local_socks_bridge(proxy: dict[str, str]) -> tuple[dict[str, str], _LocalSocksBridge]:
    parsed = urlparse(proxy["server"])
    if not parsed.hostname or not parsed.port:
        raise ValueError(f"Invalid proxy server: {proxy.get('server')!r}")
    user = unquote(proxy.get("username") or "")
    password = unquote(proxy.get("password") or "")

    port = _free_port()
    bridge = _LocalSocksBridge(
        proxy_host=parsed.hostname,
        proxy_port=int(parsed.port),
        username=user,
        password=password,
        port=port,
    )
    logger.info(
        "Starting local SOCKS bridge on 127.0.0.1:%s → socks5://%s:%s (auth-only handshake)",
        port,
        parsed.hostname,
        parsed.port,
    )
    bridge.start()
    return {"server": f"socks5://127.0.0.1:{port}"}, bridge


def stop_local_socks_bridge(bridge: _LocalSocksBridge | None) -> None:
    if bridge is None:
        return
    try:
        bridge.stop()
    except Exception:
        pass
