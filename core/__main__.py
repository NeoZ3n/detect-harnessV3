"""Run a local workspace, with optional operator-approved gateway requests."""

import argparse
import socket
import sys


def offline_guard(event: str, args: tuple) -> None:
    """Guard trusted Python socket calls. Native libpq uses a separately pinned hostaddr."""
    if not event.startswith("socket."):
        return
    gateway = sys.modules.get("core.connections")
    permits = getattr(gateway, "permits_socket", None)
    if permits is not None and permits(event, args):
        return
    if event in {"socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg"}:
        address = args[1]
        if isinstance(address, tuple) and address and address[0] in ("127.0.0.1", "::1"):
            return
    elif event in {"socket.getaddrinfo", "socket.gethostbyname"}:
        if args[0] in ("127.0.0.1", "::1", b"127.0.0.1", b"::1"):
            return
    elif event not in {"socket.getnameinfo", "socket.gethostbyaddr"}:
        return
    raise PermissionError("Only numeric loopback destinations are available offline.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--port", type=int, default=3000, help="HTTP port on 127.0.0.1 (default 3000)"
    )
    parser.add_argument(
        "--allow-connections",
        action="store_true",
        help="Allow approved model, MCP, public feed and local emulator requests",
    )
    options = parser.parse_args()
    port = options.port
    if not 1 <= port <= 65535:
        parser.error("Port must be in the range 1 to 65535.")
    sys.addaudithook(offline_guard)
    import uvicorn

    from .api import create_app

    if options.allow_connections:
        from .connections import enable_connections

        enable_connections()

    # Acquire the address before showing a sign-in code in the terminal.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("127.0.0.1", port))
            listener.listen()
        except OSError:
            parser.error("Local port unavailable. Select a free port with --port.")
        config = uvicorn.Config(
            create_app(port=port),
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            access_log=False,
            server_header=False,
            ws="none",
            loop="asyncio",
            http="h11",
        )
        server = uvicorn.Server(config)
        server.run(sockets=[listener])
        if not server.started:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
