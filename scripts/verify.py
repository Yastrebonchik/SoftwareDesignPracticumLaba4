#!/usr/bin/env python3
"""Check the lab4 stack via Nginx, optionally replacing one Pod at a time."""
import argparse
import json
import subprocess
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


def output(*args):
    return subprocess.check_output(args, text=True, timeout=60).strip()


def kubectl(*args):
    return output("kubectl", "--context=lab4", "-n", "notes", *args)


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def get(*args):
    return json.loads(kubectl("get", *args, "-o", "json"))


http = build_opener(ProxyHandler({}))


def request(path, method="GET", data=None, expected=200):
    body = json.dumps(data).encode() if data is not None else None
    req = Request(url + path, data=body, method=method,
                  headers={"Content-Type": "application/json"})
    try:
        response = http.open(req, timeout=8)
    except HTTPError as exc:
        response = exc
    with response:
        check(response.status == expected,
              f"{method} {path}: HTTP {response.status}, expected {expected}")
        if expected in (200, 201):
            return response.read().decode() if path == "/" else json.load(response)


def wait_healthy():
    deadline = time.monotonic() + 150
    while True:
        try:
            check(request("/health") == {"status": "UP"}, "Unhealthy application")
            return
        except (RuntimeError, URLError, TimeoutError, ConnectionError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(2)


def replace_pod(name):
    selector = f"app={name}"
    pods = get("pods", "-l", selector)["items"]
    active = [p for p in pods if not p["metadata"].get("deletionTimestamp")]
    check(len(active) == 1, f"Expected one active {name} Pod")
    old = active[0]
    kubectl("delete", "pod", old["metadata"]["name"], "--timeout=50s")
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        for pod in get("pods", "-l", selector)["items"]:
            ready = any(c["type"] == "Ready" and c["status"] == "True"
                        for c in pod["status"].get("conditions", []))
            if (ready and not pod["metadata"].get("deletionTimestamp")
                    and pod["metadata"]["uid"] != old["metadata"]["uid"]):
                wait_healthy()
                print(f"PASS  {name}: new Pod ready, UID "
                      f"{old['metadata']['uid'][:8]} -> {pod['metadata']['uid'][:8]}")
                return
        time.sleep(2)
    raise RuntimeError(f"No ready replacement for {name}")


def check_postgres(note):
    query = f"SELECT text FROM notes WHERE id = {int(note['id'])}"
    saved = kubectl("exec", "db-0", "--", "psql", "-U", "notes", "-d", "notes", "-Atc", query)
    check(saved == note["text"], "PostgreSQL did not return the note created via Nginx")


def verify(recovery):
    services = get("services")["items"]
    types = {s["metadata"]["name"]: s["spec"]["type"] for s in services}
    check(types == {"nginx": "NodePort", "app": "ClusterIP", "db": "ClusterIP"}, str(types))
    claim = get("pvc", "pgdata-db-0")
    check(claim["status"]["phase"] == "Bound", "PVC not bound")
    print("PASS  Only Nginx has a NodePort, PostgreSQL PVC is Bound")

    wait_healthy()
    check("Заметки" in request("/"), "Unexpected index page")
    request("/notes", "POST", {"text": "   "}, 400)
    print("PASS  GET / and /health, empty note rejected with HTTP 400")
    text = "Проверка Minikube " + uuid.uuid4().hex[:8]
    note = request("/notes", "POST", {"text": text}, 201)
    path = f"/notes/{note['id']}"
    try:
        check(note["text"] == text and note in request("/notes"), "Note missing from list")
        check(request(path) == note, "Note did not round-trip")
        check_postgres(note)
        print(f"PASS  POST /notes, GET /notes, GET {path} and PostgreSQL SELECT")
        if recovery:
            for name in ("app", "nginx", "db"):
                replace_pod(name)
                check(request(path) == note, f"Lost note after replacing {name}")
            check_postgres(note)
            current = get("pvc", "pgdata-db-0")
            check(current["metadata"]["uid"] == claim["metadata"]["uid"], "PVC replaced")
            check(current["spec"]["volumeName"] == claim["spec"]["volumeName"], "PV replaced")
            print("PASS  Same note, PVC and volume after recovery")
    finally:
        request(path, "DELETE", expected=204)
    request(path, expected=404)
    print(f"PASS  DELETE {path} returned 204, subsequent GET returned 404")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recovery", action="store_true",
                        help="delete the app, nginx and db Pods one by one (brief downtime)")
    args = parser.parse_args()
    url = "http://" + output("minikube", "-p", "lab4", "ip") + ":30080"
    print(url)
    verify(args.recovery)
