"""Servidor local para frontend-test con proxy /api -> API Gateway (evita CORS en localhost)."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_DIR = Path(__file__).resolve().parent
PORT = 3000


def _read_api_gateway_url() -> str:
    env_file = BASE_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("API_GATEWAY_URL="):
                return line.split("=", 1)[1].strip().rstrip("/")
    return "https://pszxfbn1l0.execute-api.us-east-1.amazonaws.com"


API_GATEWAY_URL = _read_api_gateway_url()


class DevHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)  # type: ignore[arg-type]

    def _proxy(self) -> None:
        target = f"{API_GATEWAY_URL}{self.path[4:]}"
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else None

        headers = {"Accept": "application/json"}
        for name in ("Authorization", "Content-Type"):
            val = self.headers.get(name)
            if val:
                headers[name] = val

        req = Request(target, data=body, headers=headers, method=self.command)
        try:
            with urlopen(req, timeout=15) as resp:
                data = resp.read()
                self.send_response(resp.status)
                content_type = resp.headers.get("Content-Type", "application/json")
                self.send_header("Content-Type", content_type)
                self.end_headers()
                self.wfile.write(data)
        except HTTPError as err:
            data = err.read()
            self.send_response(err.code)
            self.send_header("Content-Type", err.headers.get("Content-Type", "application/json"))
            self.end_headers()
            self.wfile.write(data)
        except URLError as err:
            msg = f'{{"message": "Error de conexión con API Gateway: {err.reason}"}}'.encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(msg)

    def do_GET(self) -> None:
        if self.path.startswith("/api/"):
            self._proxy()
        else:
            super().do_GET()

    def do_POST(self) -> None:
        if self.path.startswith("/api/"):
            self._proxy()
        else:
            self.send_error(405)


if __name__ == "__main__":
    print(f"Frontend listo en http://localhost:{PORT} (proxy /api -> {API_GATEWAY_URL})")
    ThreadingHTTPServer(("127.0.0.1", PORT), DevHandler).serve_forever()
