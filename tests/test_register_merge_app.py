import http.client
import importlib.util
import pathlib
import threading
import unittest
from unittest import mock
from urllib.parse import quote


PATH = pathlib.Path(__file__).resolve().parents[1] / "scripts/repo-settings/register_merge_app.py"
SPEC = importlib.util.spec_from_file_location("register_merge_app", PATH)
register = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(register)


class RegisterMergeAppTests(unittest.TestCase):
    def test_environment_must_be_public_and_restricted_to_main(self):
        repository = {"private": False}
        environment = {"deployment_branch_policy": {"custom_branch_policies": True, "protected_branches": False}}
        policies = [{"branch_policies": [{"name": "main", "type": "branch"}]}]
        with mock.patch.object(register, "gh_json", side_effect=[repository, environment, policies]):
            register.verify_environment()
        for repo, pages in (
            ({"private": True}, policies),
            (repository, [{"branch_policies": [{"name": "*", "type": "branch"}]}]),
            (repository, [{"branch_policies": []}]),
        ):
            with self.subTest(repo=repo, pages=pages):
                with mock.patch.object(register, "gh_json", side_effect=[repo, environment, pages]):
                    with self.assertRaises(ValueError):
                        register.verify_environment()

    def test_manifest_is_private_and_webhook_is_disabled(self):
        app = register.manifest(12345)
        self.assertFalse(app["public"])
        self.assertFalse(app["hook_attributes"]["active"])
        self.assertEqual(app["redirect_url"], "http://127.0.0.1:12345/callback")
        self.assertEqual(
            app["default_permissions"],
            {"contents": "write", "pull_requests": "write", "checks": "write", "issues": "write", "statuses": "read"},
        )

    def test_callback_requires_state_before_exchanging_code(self):
        with register.HTTPServer(("127.0.0.1", 0), register.Handler) as server:
            server.slug = None
            server.failed = False
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            app = {"slug": "test-app", "id": 123, "pem": "synthetic"}
            try:
                with mock.patch.object(register, "exchange", return_value=app) as exchange, \
                     mock.patch.object(register, "store_app") as store:
                    client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    client.request("GET", "/callback?state=wrong&code=synthetic")
                    response = client.getresponse()
                    self.assertEqual(response.status, 400)
                    response.read()
                    exchange.assert_not_called()
                    client.request("GET", f"/callback?state={quote(register.STATE)}&code=synthetic")
                    response = client.getresponse()
                    self.assertEqual(response.status, 200)
                    response.read()
                    client.close()
                    exchange.assert_called_once_with("synthetic")
                    store.assert_called_once_with(app)
                    self.assertEqual(server.slug, "test-app")
            finally:
                server.shutdown()
                thread.join()

    def test_private_key_is_sent_on_stdin_not_command_line(self):
        with mock.patch.object(register, "verify_environment") as verify, \
             mock.patch.object(register.subprocess, "run") as run:
            register.store_app({"pem": "synthetic", "id": 123})
        verify.assert_called_once_with()
        secret_call = run.call_args_list[0]
        self.assertEqual(secret_call.kwargs["input"], b"synthetic")
        self.assertNotIn("synthetic", secret_call.args[0])

    def test_environment_is_rechecked_before_storing_a_key(self):
        with mock.patch.object(register, "verify_environment", side_effect=ValueError), \
             mock.patch.object(register.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                register.store_app({"pem": "synthetic", "id": 123})
        run.assert_not_called()

    def test_headless_flow_requires_a_bound_return_url_and_hides_it(self):
        returned = f"https://github.com/{register.REPO}?code=synthetic&state={register.STATE}"
        app = {"slug": "test-app", "id": 123, "pem": "synthetic"}
        with mock.patch.object(register, "verify_environment"), \
             mock.patch.object(register.sys.stdin, "isatty", return_value=True), \
             mock.patch.object(register.getpass, "getpass", return_value=returned), \
             mock.patch.object(register, "exchange", return_value=app) as exchange, \
             mock.patch.object(register, "store_app") as store, \
             mock.patch("builtins.print") as output:
            register.main(["--headless"])
        exchange.assert_called_once_with("synthetic")
        store.assert_called_once_with(app)
        lines = [str(call.args[0]) for call in output.call_args_list]
        self.assertNotIn(returned, "\n".join(lines))
        url = next(line for line in lines if line.startswith("data:text/html;base64,"))
        page = base64.b64decode(url.split(",", 1)[1]).decode()
        self.assertIn("https://github.com/settings/apps/new?state=", page)

    def test_headless_flow_refuses_noninteractive_input(self):
        with mock.patch.object(register, "verify_environment"), \
             mock.patch.object(register.sys.stdin, "isatty", return_value=False), \
             mock.patch.object(register.getpass, "getpass") as prompt:
            with self.assertRaises(ValueError):
                register.main(["--headless"])
        prompt.assert_not_called()

    def test_headless_return_url_rejects_wrong_state_and_host(self):
        for value in (
            f"https://github.com/{register.REPO}?code=synthetic&state=wrong",
            f"https://example.invalid/{register.REPO}?code=synthetic&state={register.STATE}",
            "synthetic",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                register.callback_code(value)


if __name__ == "__main__":
    unittest.main()
import base64
