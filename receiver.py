import hashlib
import hmac
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SECRET = os.environ["WEBHOOK_SECRET"].encode()
PORT = int(os.environ.get("PORT", "8080"))
MAX_BODY = 64 * 1024
MAX_AGE = 300


def load_targets():
    """TARGETS: one "owner/repo=portainer-webhook-url" per line."""
    targets = {}
    for line in os.environ.get("TARGETS", "").split():
        repo, sep, url = line.partition("=")
        if sep and url:
            targets[repo.lower()] = url
    return targets


TARGETS = load_targets()


def log(message):
    print(message, flush=True)


def trigger(repo, url):
    try:
        request = urllib.request.Request(url, method="POST")
        with urllib.request.urlopen(request, timeout=120) as response:
            log(f"{repo}: redeploy triggered ({response.status})")
    except Exception as error:
        log(f"{repo}: redeploy failed: {error}")


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/hook":
            return self.reply(404, "not found")

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.reply(400, "bad length")
        if length <= 0 or length > MAX_BODY:
            return self.reply(413, "bad size")
        body = self.rfile.read(length)

        # Only accept requests signed with our shared secret
        signature = self.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(SECRET, body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            log("rejected: bad signature")
            return self.reply(401, "bad signature")

        if self.headers.get("X-GitHub-Event", "") != "deploy":
            return self.reply(400, "unknown event")

        try:
            payload = json.loads(body)
        except ValueError:
            return self.reply(400, "bad json")

        # Reject old requests
        sent = payload.get("time", 0)
        if not isinstance(sent, (int, float)) or abs(time.time() - sent) > MAX_AGE:
            log("rejected: request too old")
            return self.reply(401, "expired")

        repo = str(payload.get("repository", "")).lower()
        url = TARGETS.get(repo)
        if not url:
            log(f"{repo}: no target configured")
            return self.reply(404, "no target")

        log(f"{repo}: deploy requested")
        threading.Thread(target=trigger, args=(repo, url), daemon=True).start()
        return self.reply(202, "deploying")

    def reply(self, code, text):
        data = (text + "\n").encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        pass  # keep logs to the messages above


if __name__ == "__main__":
    log(f"receiver listening on port {PORT} for: {', '.join(TARGETS) or 'nothing'}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()