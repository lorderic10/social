"""Protocol and boundary tests; all provider traffic uses httpx.MockTransport."""

import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import httpx

from social.app.ai.client import AIClient, AIError, PROVIDERS


KEY = "test-api-secret-123456"
TOOLS = [{"type": "function", "function": {
    "name": "get_accounts", "description": "Read account names",
    "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
}}]
MESSAGES = [{"role": "user", "content": "Zeige meine Accounts."}]
PNG = b"\x89PNG\r\n\x1a\nimage data"


class AITests(unittest.TestCase):
    def client(self, provider, responses, **kwargs):
        self.requests = []

        def handler(request):
            self.requests.append(request)
            response = responses.pop(0)
            if isinstance(response, Exception):
                raise response
            if isinstance(response, httpx.Response):
                return response
            return httpx.Response(200, json=response)

        client = httpx.Client(transport=httpx.MockTransport(handler), **kwargs)
        self.addCleanup(client.close)
        return AIClient(provider, KEY, PROVIDERS[provider]["default_model"], client)

    def body(self, index):
        return json.loads(self.requests[index].content)

    def test_responses_tool_loop_preserves_reasoning_and_sends_output(self):
        reasoning = {"id": "reason-1", "type": "reasoning", "summary": [], "encrypted_content": "opaque"}
        call = {"type": "function_call", "call_id": "call-1", "name": "get_accounts", "arguments": "{}"}
        client = self.client("openai", [
            {"output": [reasoning, call]},
            {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "Ein Account."}]}]},
        ])
        execute = Mock(return_value={"accounts": ["example"]})
        self.assertEqual(client.chat(MESSAGES, "System", TOOLS, execute), "Ein Account.")
        execute.assert_called_once_with("get_accounts", {})
        self.assertFalse(self.body(0)["store"])
        self.assertEqual(self.body(1)["input"][1:3], [reasoning, call])
        self.assertEqual(self.body(1)["input"][3]["call_id"], "call-1")
        self.assertEqual(json.loads(self.body(1)["input"][3]["output"]), {"accounts": ["example"]})
        self.assertEqual(self.requests[0].url.path, "/v1/responses")
        self.assertEqual(self.requests[0].headers["authorization"], "Bearer " + KEY)
        self.assertNotIn(KEY, self.requests[0].content.decode())
        self.assertEqual(MESSAGES, [{"role": "user", "content": "Zeige meine Accounts."}])

    def test_anthropic_groups_parallel_results_after_full_assistant_content(self):
        content = [{"type": "text", "text": "Ich sehe nach."},
                   {"type": "tool_use", "id": "t1", "name": "get_accounts", "input": {}},
                   {"type": "tool_use", "id": "t2", "name": "get_accounts", "input": {}}]
        client = self.client("anthropic", [
            {"content": content, "stop_reason": "tool_use"},
            {"content": [{"type": "text", "text": "Fertig."}], "stop_reason": "end_turn"},
        ])
        self.assertEqual(client.chat(MESSAGES, "System", TOOLS, lambda *_: "OK"), "Fertig.")
        history = self.body(1)["messages"]
        self.assertEqual(history[-2], {"role": "assistant", "content": content})
        self.assertEqual([item["tool_use_id"] for item in history[-1]["content"]], ["t1", "t2"])
        self.assertEqual(history[-1]["role"], "user")
        self.assertEqual(self.body(0)["tools"][0]["input_schema"], TOOLS[0]["function"]["parameters"])
        self.assertEqual(self.requests[0].headers["x-api-key"], KEY)
        self.assertEqual(self.requests[0].headers["anthropic-version"], "2023-06-01")

    def test_compatible_providers_retain_reasoning_tool_ids_and_think_tags(self):
        for provider in ("deepseek", "minimax"):
            with self.subTest(provider=provider):
                message = {"role": "assistant", "content": "<think>internal</think>", "reasoning_content": "opaque reasoning",
                           "tool_calls": [{"id": "t1", "type": "function", "function": {"name": "get_accounts", "arguments": "{}"}}]}
                client = self.client(provider, [
                    {"choices": [{"message": message, "finish_reason": "tool_calls"}]},
                    {"choices": [{"message": {"role": "assistant", "content": "<think>hidden</think>Fertig."}, "finish_reason": "stop"}]},
                ])
                self.assertEqual(client.chat(MESSAGES, "System", TOOLS, lambda *_: "OK"), "Fertig.")
                self.assertEqual(self.body(1)["messages"][-2], message)
                self.assertEqual(self.body(1)["messages"][-1], {"role": "tool", "tool_call_id": "t1", "content": "OK"})

    def test_undeclared_tool_and_bad_arguments_are_never_dispatched(self):
        client = self.client("openai", [
            {"output": [
                {"type": "function_call", "call_id": "c1", "name": "run_shell", "arguments": "{}"},
                {"type": "function_call", "call_id": "c2", "name": "get_accounts", "arguments": "[]"},
                {"type": "function_call", "call_id": "c3", "name": "get_accounts", "arguments": "not-json"},
            ]},
            {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Fehler behandelt."}]}]},
        ])
        execute = Mock()
        self.assertEqual(client.chat(MESSAGES, "System", TOOLS, execute), "Fehler behandelt.")
        execute.assert_not_called()
        results = [item for item in self.body(1)["input"] if item.get("type") == "function_call_output"]
        self.assertEqual(len(results), 3)
        self.assertTrue(all("error" in json.loads(result["output"]) for result in results))

    def test_tool_round_limit_prevents_unbounded_work(self):
        call = {"output": [{"type": "function_call", "call_id": "c", "name": "get_accounts", "arguments": "{}"}]}
        client = self.client("openai", [call] * (AIClient.MAX_TOOL_ROUNDS + 1))
        execute = Mock(return_value="OK")
        with self.assertRaisesRegex(AIError, "Agentenschritte"):
            client.chat(MESSAGES, "System", TOOLS, execute)
        self.assertEqual(execute.call_count, AIClient.MAX_TOOL_ROUNDS)
        self.assertEqual(len(self.requests), AIClient.MAX_TOOL_ROUNDS + 1)

    def test_tool_call_limit_bounds_parallel_calls(self):
        calls = [{"type": "function_call", "call_id": str(i), "name": "get_accounts", "arguments": "{}"}
                 for i in range(AIClient.MAX_TOOL_CALLS + 1)]
        client = self.client("openai", [{"output": calls}])
        execute = Mock(return_value="OK")
        with self.assertRaisesRegex(AIError, "Agentenaktionen"):
            client.chat(MESSAGES, "System", TOOLS, execute)
        self.assertEqual(execute.call_count, AIClient.MAX_TOOL_CALLS)

    def test_oversized_chat_payload_is_rejected_before_request(self):
        client = self.client("openai", [])
        client.MAX_REQUEST_BYTES = 500
        with self.assertRaisesRegex(AIError, "Anfrage ist zu groß"):
            client.chat([{"role": "user", "content": "a" * 1000}], "System", [], Mock())
        self.assertEqual(self.requests, [])

    def test_oversized_tool_arguments_are_not_dispatched(self):
        client = self.client("openai", [
            {"output": [{"type": "function_call", "call_id": "c", "name": "get_accounts",
                         "arguments": json.dumps({"huge": "a" * 100})}]},
            {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Fehler behandelt."}]}]},
        ])
        client.MAX_TOOL_ARGUMENT_BYTES = 10
        execute = Mock()
        client.chat(MESSAGES, "System", TOOLS, execute)
        execute.assert_not_called()
        self.assertIn("zu groß", json.loads(self.body(1)["input"][-1]["output"])["error"])

    def test_oversized_tool_result_is_replaced_with_explicit_error(self):
        client = self.client("anthropic", [
            {"content": [{"type": "tool_use", "id": "t1", "name": "get_accounts", "input": {}}]},
            {"content": [{"type": "text", "text": "Ergebnis zu groß."}]},
        ])
        client.MAX_TOOL_RESULT_BYTES = 50
        client.chat(MESSAGES, "System", TOOLS, lambda *_: {"data": "x" * 1000})
        result = self.body(1)["messages"][-1]["content"][0]
        self.assertTrue(result["is_error"])
        self.assertIn("zu groß", json.loads(result["content"])["error"])
        self.assertNotIn("x" * 100, result["content"])

    def test_keys_are_redacted_from_tool_results_prompts_and_final_answers(self):
        client = self.client("openai", [
            {"output": [{"type": "function_call", "call_id": "c", "name": "get_accounts", "arguments": "{}"}]},
            {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Leaked: " + KEY}]}]},
        ])
        answer = client.chat([{"role": "user", "content": KEY}], KEY, TOOLS, lambda *_: {"key": KEY})
        self.assertNotIn(KEY, answer)
        self.assertTrue(all(KEY.encode() not in request.content for request in self.requests))

    def test_tool_exception_details_are_not_sent_to_provider(self):
        client = self.client("anthropic", [
            {"content": [{"type": "tool_use", "id": "t1", "name": "get_accounts", "input": {}}]},
            {"content": [{"type": "text", "text": "Fehler"}]},
        ])
        client.chat(MESSAGES, "System", TOOLS, Mock(side_effect=ValueError("password=secret-password")))
        result = self.body(1)["messages"][-1]["content"][0]
        self.assertTrue(result["is_error"])
        self.assertNotIn("secret-password", self.requests[1].content.decode())

    def test_http_auth_and_rate_limit_errors_never_echo_provider_body(self):
        for status in (400, 401, 403, 404, 429, 500):
            with self.subTest(status=status):
                client = self.client("openai", [httpx.Response(status, json={"error": {"message": KEY}})])
                with self.assertRaises(AIError) as error:
                    client.chat(MESSAGES, "System", [], Mock())
                self.assertNotIn(KEY, str(error.exception))

    def test_invalid_or_empty_responses_are_reported_clearly(self):
        for provider, response in [("openai", httpx.Response(200, content=b"not JSON")),
                                   ("openai", {"output": []}), ("deepseek", {"choices": []}),
                                   ("minimax", {"base_resp": {"status_code": 1004, "status_msg": KEY}})]:
            with self.subTest(provider=provider, response=response):
                client = self.client(provider, [response])
                with self.assertRaises(AIError) as error:
                    client.chat(MESSAGES, "System", [], Mock())
                self.assertNotIn(KEY, str(error.exception))

    def test_timeout_has_friendly_message(self):
        client = self.client("openai", [httpx.ReadTimeout(KEY)])
        with self.assertRaisesRegex(AIError, "langsam") as error:
            client.chat(MESSAGES, "System", [], Mock())
        self.assertNotIn(KEY, str(error.exception))

    def test_openai_image_base64_is_saved(self):
        client = self.client("openai", [{"data": [{"b64_json": base64.b64encode(PNG).decode()}]}])
        with tempfile.TemporaryDirectory() as directory:
            result = client.generate_image("Bäume", "gpt-image-1.5", Path(directory))
            self.assertEqual(Path(result["path"]).read_bytes(), PNG)
            self.assertEqual(result["metadata"]["model"], "gpt-image-1.5")
        self.assertEqual(self.requests[0].url.path, "/v1/images/generations")

    @unittest.skipIf(os.name == "nt", "POSIX file modes")
    def test_generated_media_is_private_even_with_permissive_umask(self):
        client = self.client("openai", [{"data": [{"b64_json": base64.b64encode(PNG).decode()}]}])
        with tempfile.TemporaryDirectory() as directory:
            old_mask = os.umask(0)
            try:
                result = client.generate_image("Bild", "gpt-image-1.5", Path(directory) / "generated")
            finally:
                os.umask(old_mask)
            path = Path(result["path"])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)

    def test_minimax_image_download_never_receives_api_or_client_auth(self):
        client = self.client("minimax", [
            {"id": "trace", "data": {"image_urls": ["https://8.8.8.8/generated.png"]}, "base_resp": {"status_code": 0}},
            httpx.Response(200, content=PNG),
        ], auth=("client-user", "client-password"), headers={"x-api-key": "client-secret"})
        # API request overrides its own authorization, but CDN must inherit neither.
        with tempfile.TemporaryDirectory() as directory:
            result = client.generate_image("Bäume", "image-01", Path(directory))
            self.assertEqual(Path(result["path"]).read_bytes(), PNG)
            self.assertEqual(result["remote_id"], "trace")
        self.assertNotIn("authorization", self.requests[1].headers)
        self.assertNotIn("x-api-key", self.requests[1].headers)
        self.assertEqual(self.requests[0].headers["authorization"], "Bearer " + KEY)
        self.assertEqual(self.requests[0].url.path, "/v1/image_generation")

    def test_media_download_refuses_local_urls_and_redirects(self):
        for url in ("http://8.8.8.8/a", "https://127.0.0.1/a", "https://localhost/a", "https://[::1]/a", "https://user:pass@8.8.8.8/a"):
            with self.subTest(url=url):
                client = self.client("minimax", [{"data": {"image_urls": [url]}}])
                with tempfile.TemporaryDirectory() as directory:
                    with self.assertRaises(AIError):
                        client.generate_image("Bild", "image-01", Path(directory))
                    self.assertEqual(list(Path(directory).iterdir()), [])
                self.assertEqual(len(self.requests), 1)
        client = self.client("minimax", [{"data": {"image_urls": ["https://8.8.8.8/a"]}},
                                         httpx.Response(302, headers={"Location": "https://127.0.0.1/"})])
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(AIError):
                client.generate_image("Bild", "image-01", Path(directory))
        self.assertEqual(len(self.requests), 2)

    def test_download_rejects_hostname_resolving_to_private_network(self):
        client = self.client("minimax", [{"data": {"image_urls": ["https://media.example.invalid/a"]}}])
        with tempfile.TemporaryDirectory() as directory, patch("social.app.ai.client.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("10.0.0.1", 443)),
        ]):
            with self.assertRaisesRegex(AIError, "Lokale"):
                client.generate_image("Bild", "image-01", Path(directory))
        self.assertEqual(len(self.requests), 1)

    def test_image_extension_matches_downloaded_jpeg(self):
        jpeg = b"\xff\xd8\xff\xe0jpeg-data"
        client = self.client("minimax", [{"data": {"image_urls": ["https://8.8.8.8/a"]}},
                                         httpx.Response(200, content=jpeg)])
        with tempfile.TemporaryDirectory() as directory:
            result = client.generate_image("Bild", "image-01", Path(directory))
            self.assertEqual(Path(result["path"]).suffix, ".jpg")
            self.assertEqual(Path(result["path"]).read_bytes(), jpeg)

    def test_download_size_limit_cleans_partial_file(self):
        client = self.client("minimax", [{"data": {"image_urls": ["https://8.8.8.8/a"]}},
                                         httpx.Response(200, content=PNG)])
        client.MAX_IMAGE_BYTES = 1
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(AIError, "Downloadlimit"):
                client.generate_image("Bild", "image-01", Path(directory))
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_minimax_video_lifecycle_and_real_endpoints(self):
        client = self.client("minimax", [
            {"task_id": "task_123", "base_resp": {"status_code": 0}},
            {"status": "Processing"},
            {"status": "Success", "file_id": "file_1"},
            {"file": {"download_url": "https://8.8.8.8/generated.mp4"}},
            httpx.Response(200, content=b"video bytes"),
        ])
        started = client.start_video("Wald", "MiniMax-Hailuo-2.3")
        self.assertEqual(started, {"remote_id": "task_123", "status": "queued"})
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(client.poll_video(started["remote_id"], Path(directory)), {"status": "in_progress"})
            completed = client.poll_video(started["remote_id"], Path(directory))
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(Path(completed["path"]).read_bytes(), b"video bytes")
        self.assertEqual(self.requests[0].url.path, "/v1/video_generation")
        self.assertEqual(self.requests[1].url.path, "/v1/query/video_generation")
        self.assertEqual(self.requests[1].url.params["task_id"], "task_123")
        self.assertEqual(self.requests[3].url.path, "/v1/files/retrieve")
        self.assertNotIn("authorization", self.requests[4].headers)

    def test_minimax_failed_video_is_terminal(self):
        client = self.client("minimax", [{"status": "Fail"}])
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(client.poll_video("123", Path(directory))["status"], "failed")

    def test_h3_nc_video_lifecycle_resumes_by_model_and_downloads_without_auth(self):
        self.assertEqual(PROVIDERS["minimax"]["video_models"][0], "MiniMax-Hailuo-2.3")
        self.assertIn("MiniMax-H3-NC", PROVIDERS["minimax"]["video_models"])
        client = self.client("minimax", [
            {"task_id": "job_42"},
            {"task": {"id": "job_42", "status": "queued"}},
            {"task": {"id": "job_42", "status": "running"}},
            {"task": {"id": "job_42", "status": "succeeded",
                      "content": {"url": "https://8.8.8.8/video.mp4?signature=temporary"}}},
            httpx.Response(200, content=b"video bytes"),
        ])
        result = client.start_video("Am Strand", "MiniMax-H3-NC")
        self.assertEqual(result, {"remote_id": "job_42", "status": "queued"})
        self.assertEqual(self.body(0), {
            "model": "MiniMax-H3-NC", "content": [{"type": "text", "text": "Am Strand"}],
            "duration": 6, "resolution": "768P", "ratio": "9:16", "generate_audio": True,
        })
        self.assertEqual(str(self.requests[0].url), "https://api.minimax.io/v2/video_generation")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            self.assertEqual(client.poll_video("job_42", target), {"status": "queued"})
            resumed = AIClient("minimax", KEY, "MiniMax-H3-NC", client.client)
            self.assertEqual(resumed.poll_video("job_42", target), {"status": "in_progress"})
            completed = resumed.poll_video("job_42", target)
            self.assertEqual(completed["status"], "completed")
            self.assertEqual(Path(completed["path"]).read_bytes(), b"video bytes")
        for request in self.requests[1:4]:
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.path, "/v2/query/video_generation/job_42")
            self.assertEqual(request.headers["authorization"], "Bearer " + KEY)
        self.assertNotIn("authorization", self.requests[4].headers)
        self.assertEqual(len(self.requests), 5)

    def test_h3_nc_reference_images_are_embedded_in_order(self):
        client = self.client("minimax", [{"task_id": "123"}])
        with tempfile.TemporaryDirectory() as directory:
            sources = tuple(Path(directory) / f"{n}.jpg" for n in range(3))
            for n, source in enumerate(sources):
                source.write_bytes(b"\xff\xd8\xff" + bytes([n]))
            client.start_video("Figuren " + KEY, "MiniMax-H3-NC", reference_images=sources)
            text, *images = self.body(0)["content"]
            self.assertEqual(text, {"type": "text", "text": "Figuren [API-Key entfernt]"})
            self.assertEqual(len(images), 3)
            for image, source in zip(images, sources):
                self.assertEqual(image, {
                    "type": "image_url", "role": "reference_image",
                    "image_url": {"url": "data:image/jpeg;base64," +
                                  base64.b64encode(source.read_bytes()).decode("ascii")},
                })

    def test_h3_nc_rejects_bad_inputs_before_starting_any_task(self):
        client = self.client("minimax", [])
        with self.assertRaisesRegex(AIError, "7000"):
            client.start_video("x" * 7001, "MiniMax-H3-NC")
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / "image.jpg"
            for refs in ((image,), (image,) * 4, (Path(directory),)):
                with self.assertRaises(AIError):
                    client.start_video("Film", "MiniMax-H3-NC", reference_images=refs)
            image.write_bytes(PNG)
            with self.assertRaisesRegex(AIError, "JPEG"):
                client.start_video("Film", "MiniMax-H3-NC", reference_images=(image,))
            image.write_bytes(b"\xff\xd8\xffimage")
            with self.assertRaises(AIError):
                client.start_video("Film", "MiniMax-Hailuo-2.3", reference_images=(image,))
            client.MAX_H3_REQUEST_BYTES = 100
            with self.assertRaisesRegex(AIError, "zu groß"):
                client.start_video("Film", "MiniMax-H3-NC", reference_images=(image,))
        self.assertEqual(self.requests, [])

    def test_h3_nc_failures_do_not_expose_provider_details(self):
        for status in ("failed", "cancelled"):
            client = self.client("minimax", [{"task": {"status": status, "error": {"message": KEY}}}])
            with tempfile.TemporaryDirectory() as directory:
                resumed = AIClient("minimax", KEY, "MiniMax-H3-NC", client.client)
                result = resumed.poll_video("123", Path(directory))
                self.assertEqual(result["status"], status)
                self.assertNotIn(KEY, result["error"])
        client = self.client("minimax", [httpx.Response(402, json={"error": {"message": KEY}})])
        with self.assertRaisesRegex(AIError, "Guthaben") as caught:
            client.start_video("Film", "MiniMax-H3-NC")
        self.assertNotIn(KEY, str(caught.exception))

    def test_h3_nc_invalid_poll_response_does_not_trigger_download(self):
        for task in (None, "invalid", {"status": "unknown"}, {"status": "succeeded"},
                     {"id": "other", "status": "succeeded", "content": {"url": "https://8.8.8.8/a"}},
                     {"status": "succeeded", "content": {"url": "http://127.0.0.1/a"}}):
            with self.subTest(task=task), tempfile.TemporaryDirectory() as directory:
                client = self.client("minimax", [{"task": task}])
                resumed = AIClient("minimax", KEY, "MiniMax-H3-NC", client.client)
                with self.assertRaises(AIError):
                    resumed.poll_video("123", Path(directory))
                self.assertEqual(len(self.requests), 1)
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_no_removed_sora_model_is_advertised(self):
        self.assertEqual(PROVIDERS["openai"]["video_models"], [])
        self.assertTrue(PROVIDERS["minimax"]["video_models"])

    def test_explicit_legacy_openai_video_configuration_uses_real_endpoints(self):
        client = self.client("openai", [
            {"id": "video_1", "status": "queued"},
            {"status": "completed"},
            httpx.Response(200, content=b"legacy-video"),
        ])
        task = client.start_video("Wald", "sora-2")
        with tempfile.TemporaryDirectory() as directory:
            result = client.poll_video(task["remote_id"], Path(directory))
            self.assertEqual(Path(result["path"]).read_bytes(), b"legacy-video")
        self.assertEqual([r.url.path for r in self.requests],
                         ["/v1/videos", "/v1/videos/video_1", "/v1/videos/video_1/content"])

    def test_unsupported_media_and_invalid_remote_id_make_no_requests(self):
        client = self.client("anthropic", [])
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(AIError):
                client.generate_image("Bild", "model", Path(directory))
            with self.assertRaises(AIError):
                client.poll_video("../../secrets", Path(directory))
        with self.assertRaises(AIError):
            client.start_video("Video", "model")
        self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main()
