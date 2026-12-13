from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import os
from pathlib import Path
from struct import unpack
import subprocess
from tempfile import TemporaryFile
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


RUNTIME = Path("/lab/runtime")
CADDY = RUNTIME / "bin/caddy"
CONFIG = RUNTIME / "Caddyfile"
SITE = "http://target:8080"
DEPLOY = ("ansible-playbook", "caddy_deploy.yml")


def command(*args):
    print(f"$ {' '.join(map(str, args))}", flush=True)
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout, end="", flush=True)
    result.check_returncode()
    return result.stdout


def ensure(condition, message):
    if not condition:
        raise RuntimeError(message)


def read_page(server, expected_header):
    deadline = time.monotonic() + 20
    while server.poll() is None and time.monotonic() < deadline:
        try:
            with urlopen("http://127.0.0.1:8080/", timeout=3) as response:
                data = response.read()
                ensure(response.status == 200, f"Unexpected status: {response.status}")
                value = response.headers["X-Lab-Managed-By"]
                ensure(value == expected_header, f"Unexpected X-Lab-Managed-By: {value}")
                ensure(b"<h1>Hello, Caddy!</h1>" in data, "Custom homepage does not match")
                print(f"GET / -> {response.status} | X-Lab-Managed-By: {value} | Hello, Caddy!")
                return data
        except URLError:
            time.sleep(0.4)
    raise RuntimeError("Caddy did not return the expected page")


def render(route, filename, height):
    width = 1150
    params = urlencode({"url": SITE + route, "width": width, "height": height, "timeout": 30, "encoding": "png"})
    headers = {"X-Auth-Token": os.environ["ITMO_CADDY_RENDERER_TOKEN"]}
    request = Request(f"http://renderer:8081/render?{params}", headers=headers)
    with urlopen(request, timeout=40) as response:
        png = response.read()
        content_type = response.headers.get("Content-Type")
    ensure(
        content_type == "image/png" and png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) >= 24,
        f"Renderer returned {content_type}, {len(png)} bytes",
    )
    ensure(unpack(">II", png[16:24]) == (width, height), f"Unexpected image size for {filename}")
    (RUNTIME / "evidence" / filename).write_bytes(png)
    print(f"Saved {filename} ({len(png)} bytes)")


def capture_transcript(crud):
    findings = [
        line.strip() for line in crud.splitlines()
        if line.startswith("TASK [") or any(value in line for value in ("Original text", "New text", "File absent"))
    ]
    findings.extend(line.strip() for line in crud.splitlines() if line.startswith("local_server "))
    transcript = escape("\n".join(findings))
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Ansible run output</title>'
        '<body style="margin:0;padding:36px;background:#17242a;color:#e8f3ef">'
        '<h1 style="font:600 24px system-ui">ansible-playbook file_crud.yml</h1>'
        f'<pre style="font:16px/1.65 monospace">{transcript}</pre></body></html>'
    )
    path = RUNTIME / "www/deployment.html"
    path.write_text(html, encoding="utf-8")
    try:
        with urlopen("http://127.0.0.1:8080/deployment.html", timeout=3) as response:
            ensure(response.read().decode("utf-8") == html, "Caddy did not serve the captured transcript")
        render("/deployment.html", "01-file-operations.png", 540)
    finally:
        path.unlink()


def main():
    print(f"UTC {datetime.now(timezone.utc).isoformat(timespec='seconds')}", flush=True)
    started = time.monotonic()
    (RUNTIME / "evidence").mkdir(exist_ok=True)
    command("ansible", "--version")
    command("ansible", "my_servers", "-m", "ansible.builtin.ping")
    command("ansible-playbook", "--syntax-check", "file_crud.yml")
    command("ansible-playbook", "--syntax-check", "caddy_deploy.yml")
    crud = command("ansible-playbook", "file_crud.yml")
    ensure(not (RUNTIME / "ansible-lab.txt").exists(), "CRUD left a file in the runtime directory")
    command(*DEPLOY)
    command(CADDY, "version")
    command(CADDY, "validate", "--config", CONFIG, "--adapter", "caddyfile")
    with TemporaryFile() as server_log:
        server = subprocess.Popen(
            [CADDY, "run", "--config", CONFIG, "--adapter", "caddyfile"],
            stdout=server_log,
            stderr=subprocess.STDOUT,
        )
        try:
            before = read_page(server, "Ansible-Lab")
            revised = (*DEPLOY, "--extra-vars", "lab_header_value=Ansible-Lab-Revised")
            updated = command(*revised)
            ensure("RUNNING HANDLER [caddy_deploy : Reload running Caddy]" in updated, "Expected reload handler")
            after = read_page(server, "Ansible-Lab-Revised")
            ensure(before == after, "Homepage bytes changed during header reload")
            print(f"Caddy PID {server.pid} alive after reload | homepage SHA256: {sha256(after).hexdigest()}")
            repeated = command(*revised)
            ensure("changed=0" in repeated and "failed=0" in repeated, "Repeated deployment was not idempotent")
            ensure("RUNNING HANDLER" not in repeated, "Unexpected reload on an identical deployment")
            capture_transcript(crud)
            render("/", "02-caddy-homepage.png", 565)
        except Exception:
            server_log.seek(0)
            print(server_log.read().decode("utf-8", errors="replace"), flush=True)
            raise
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
    print(f"PASS | {time.monotonic() - started:.1f} s", flush=True)


if __name__ == "__main__":
    main()
