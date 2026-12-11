#!/usr/bin/env python3
"""Owner-only, local GitHub App manifest registration for the future merger."""

import argparse
import base64
import getpass
import html
import json
import re
import secrets
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import warnings
from http.server import BaseHTTPRequestHandler, HTTPServer


REPO = "kivarsha/changelog"
ENVIRONMENT = "factory"
STATE = secrets.token_urlsafe(32)
PATH_TOKEN = secrets.token_urlsafe(32)


def gh_json(*args):
    output = subprocess.run(
        ["gh", "api", "--hostname", "github.com", *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ).stdout
    return json.loads(output)


def verify_environment():
    repo = gh_json(f"repos/{REPO}")
    environment = gh_json(f"repos/{REPO}/environments/{ENVIRONMENT}")
    pages = gh_json(
        "--paginate", "--slurp",
        f"repos/{REPO}/environments/{ENVIRONMENT}/deployment-branch-policies",
    )
    policy = environment.get("deployment_branch_policy") or {}
    branches = [entry for page in pages for entry in page.get("branch_policies", [])]
    if (
        repo.get("private") is not False
        or policy.get("custom_branch_policies") is not True
        or policy.get("protected_branches") is not False
        or len(branches) != 1
        or branches[0].get("name") != "main"
        or branches[0].get("type") != "branch"
    ):
        raise ValueError("The public repository and main-only factory environment must be verified first.")


def manifest(port=None):
    redirect = f"http://127.0.0.1:{port}/callback" if port else f"https://github.com/{REPO}"
    return {
        "name": "Changelog Factory Merge",
        "url": f"https://github.com/{REPO}",
        "redirect_url": redirect,
        "public": False,
        "hook_attributes": {"url": f"https://github.com/{REPO}", "active": False},
        "default_permissions": {
            "contents": "write",
            "pull_requests": "write",
            "checks": "write",
            "issues": "write",
            "statuses": "read",
        },
        "default_events": [],
    }


def form(port=None):
    data = html.escape(json.dumps(manifest(port)), quote=True)
    return (
        f'<form method="post" action="https://github.com/settings/apps/new?state={STATE}">'
        f'<input type="hidden" name="manifest" value="{data}">'
        '<button type="submit">Register the merge App on GitHub</button></form>'
    )


def callback_code(url):
    parsed = urllib.parse.urlsplit(url)
    params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "github.com"
        or parsed.path != f"/{REPO}"
        or params.get("state") != [STATE]
        or len(params.get("code", [])) != 1
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", params["code"][0])
    ):
        raise ValueError("Invalid registration response.")
    return params["code"][0]


def exchange(code):
    request = urllib.request.Request(
        f"https://api.github.com/app-manifests/{code}/conversions",
        data=b"",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "changelog-factory-setup"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        app = json.load(response)
    if (
        type(app.get("id")) is not int
        or app["id"] <= 0
        or not isinstance(app.get("pem"), str)
        or not app["pem"].startswith("-----BEGIN ")
        or not isinstance(app.get("slug"), str)
        or not re.fullmatch(r"[a-z0-9-]+", app["slug"])
    ):
        raise ValueError("GitHub returned an invalid App registration.")
    return app


def store_app(app):
    verify_environment()
    subprocess.run(
        ["gh", "secret", "set", "FACTORY_MERGE_APP_PRIVATE_KEY", "--repo", f"github.com/{REPO}", "--env", ENVIRONMENT],
        input=app["pem"].encode(),
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    subprocess.run(
        ["gh", "variable", "set", "FACTORY_MERGE_APP_ID", "--repo", f"github.com/{REPO}", "--env", ENVIRONMENT, "--body", str(app["id"])],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        pass

    def respond(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; form-action https://github.com")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.respond(400, "Invalid request.")
            return
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == f"/start/{PATH_TOKEN}" and not parsed.query:
            self.respond(200, form(self.server.server_port))
            return
        params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        if (
            parsed.path != "/callback"
            or params.get("state") != [STATE]
            or len(params.get("code", [])) != 1
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", params["code"][0])
        ):
            self.respond(400, "Invalid request.")
            return
        try:
            app = exchange(params["code"][0])
            store_app(app)
        except (ValueError, OSError, subprocess.SubprocessError):
            self.server.failed = True
            self.respond(500, "Registration failed. Return to the terminal.")
            return
        self.server.slug = app["slug"]
        self.respond(200, "Registration completed. Return to the terminal to install the App.")


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headless", action="store_true", help="print a form URL and securely paste the return URL")
    options = parser.parse_args(args)
    verify_environment()
    if options.headless:
        if not sys.stdin.isatty():
            raise ValueError("A private interactive terminal is required.")
        encoded = base64.b64encode(form().encode()).decode("ascii")
        print("Share this one-time form URL only with the owner; paste it into the browser address bar:")
        print(f"data:text/html;base64,{encoded}", flush=True)
        print("After registration, securely paste the full return URL below; never send it in chat.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            returned_url = getpass.getpass("Return URL (hidden): ")
        app = exchange(callback_code(returned_url))
        store_app(app)
        print(f"Install the private App only on {REPO}: https://github.com/apps/{app['slug']}/installations/new")
        return
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 1
        server.slug = None
        server.failed = False
        print("Run only on your own trusted computer. Do not share the following local URL.")
        print(f"http://127.0.0.1:{server.server_port}/start/{PATH_TOKEN}", flush=True)
        deadline = time.monotonic() + 3600
        while not server.slug and not server.failed and time.monotonic() < deadline:
            server.handle_request()
        if not server.slug:
            raise ValueError("Registration did not complete; inspect the App settings before retrying.")
        print(f"Install the private App only on {REPO}: https://github.com/apps/{server.slug}/installations/new")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError, getpass.GetPassWarning):
        print("App setup failed. No credential was printed; check the prerequisites before retrying.", file=sys.stderr)
        sys.exit(1)
