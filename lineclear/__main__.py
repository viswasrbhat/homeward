"""python -m lineclear [--lan] [--port 8000]

The shop opens on the port, the approvers' site on the next one.
"""

import argparse
import contextlib
import http.client
import json
import socket
import sys
import webbrowser
from threading import Timer

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(prog="lineclear")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--lan", action="store_true", help="let phones on the same Wi-Fi open it")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    from .web import app, service

    ports = {args.port: "shop", args.port + 1: "desk"}
    address, there = _address() if args.lan else "", [_at("127.0.0.1", port) for port in ports]
    running = there == [service.id] * 2
    if running and address and _at(address, args.port) != service.id:
        sys.exit("\n  It already runs, but only for this computer. Stop it, then start it with --lan.\n")
    if not running and (taken := [port for port, who in zip(ports, there, strict=True) if who is not None]):
        sys.exit(f"\n  Port {taken[0]} is in use, by another program or an older copy of this one."
                 f"\n  Stop that first, or add --port {args.port + 10}.\n")

    here = address or "localhost"
    print(f"\n  Shop       http://{here}:{args.port}")
    print(f"  Approvers  http://{here}:{args.port + 1}")
    print("\n  Staff codes, for an approver's first sign-in:")
    for name, code in service.codes.of.items():
        print(f"    {name:<12} {code}")
    shop = f"http://localhost:{args.port}"
    if running:
        print("\n  It already runs, so this only opens it. To use a changed .env, stop it first.\n")
        if not args.no_browser:
            webbrowser.open(shop)
        return
    if address:
        print("\n  If your firewall asks, allow Python. Phones cannot connect otherwise.")
    if not service.settings.has_model:
        print("\n  No GOOGLE_API_KEY in .env, so the basic planner is answering.")
    print(flush=True)  # a log file would hold the codes back
    if not args.no_browser:
        Timer(1.0, webbrowser.open, [shop]).start()
    service.sites = ports
    _serve(app, "0.0.0.0" if address else "127.0.0.1", list(ports))


def _serve(app, host: str, ports: list[int]) -> None:
    lines = [socket.create_server((host, port)) for port in ports]
    with contextlib.suppress(KeyboardInterrupt):  # Ctrl+C is the normal way to stop it
        uvicorn.Server(uvicorn.Config(app, log_level="warning", server_header=False)).run(sockets=lines)


def _at(host: str, port: int) -> str | None:
    """Which copy of the app answers there. Empty for another program, None for nobody."""
    line = http.client.HTTPConnection(host, port, timeout=1)
    try:
        line.request("GET", "/healthz")
        return str(json.loads(line.getresponse().read()).get("id", ""))
    except OSError:
        return None
    except (http.client.HTTPException, ValueError, AttributeError):
        return ""
    finally:
        line.close()


def _address() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # picks the right network card, sends nothing
            return s.getsockname()[0]
    except OSError:
        sys.exit("\n  --lan needs a network. Join the Wi-Fi first.\n")


if __name__ == "__main__":
    main()
