import base64
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from main import (
    GeminiClient,
    GeminiError,
    TTS_MODEL,
    is_recently_repeated,
    read_api_keys,
)


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self.ok = 200 <= status_code < 300
        self.text = ""
        self.payload = payload or {}

    def json(self):
        return self.payload


class GeminiClientTests(unittest.TestCase):
    def test_reads_api_keys_one_per_line_and_ignores_comments(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "api_keys.txt"
            path.write_text("# comment\nkey-a\n\n  key-b  \n", encoding="utf-8")
            with patch("main.API_KEYS_PATH", path):
                keys = read_api_keys()

        self.assertEqual(keys, [("line 2", "key-a"), ("line 4", "key-b")])

    def test_retries_with_backup_key_after_rate_limit(self):
        client = GeminiClient([("first", "key-a"), ("second", "key-b")], "model")
        success = FakeResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "やあ！"}]}}]},
        )
        with patch(
            "main.requests.post",
            side_effect=[
                FakeResponse(429),
                success,
                success,
            ],
        ) as post:
            answer = client.respond(b"image", "")
            follow_up = client.respond(b"image", "")

        self.assertEqual(answer, "やあ！")
        self.assertEqual(follow_up, "やあ！")
        self.assertEqual(
            [call.kwargs["params"]["key"] for call in post.call_args_list],
            ["key-a", "key-b", "key-b"],
        )

    def test_sends_minecraft_knowledge_with_screen_request(self):
        client = GeminiClient([("first", "key-a")], "gemini-3.5-flash-lite")
        success = FakeResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "[SILENT]"}]}}]},
        )
        with patch("main.requests.post", return_value=success) as post:
            client.respond(b"image", "あなた: Java版で遊んでいます")

        prompt = post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("ゾンビ・スケルトン・クリーパー", prompt)
        self.assertIn("ユーザーが教えた遊び方や目標を優先", prompt)
        self.assertIn("Java版で遊んでいます", prompt)

    def test_respond_includes_selected_tone_preset(self):
        client = GeminiClient([("first", "key-a")], "gemini-3.5-flash-lite")
        success = FakeResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": "[SILENT]"}]}}]},
        )
        with patch("main.requests.post", return_value=success) as post:
            client.respond(b"image", "", "gyaru")

        prompt = post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn("選択された口調は「ギャル」", prompt)
        self.assertIn("女の子の相棒として話してください", prompt)
        self.assertIn("明るくノリのいいギャル口調", prompt)
        self.assertIn("まじで鉄見つけたのアツいじゃん", prompt)

    def test_suppresses_near_duplicate_replies_until_user_speaks(self):
        previous = (
            "相棒: また暗いところにひとりで入っちゃったの……？心配しちゃった……。"
            "松明しっかり置いて、私を置いていかないでよね……そばにいてほしいな。"
        )
        repeated = (
            "また暗いところにひとりで入っちゃったの……？心配しちゃった……。"
            "しっかり松明置いて、私を置いていかないでよね……そばにいてほしいな。"
        )
        self.assertTrue(is_recently_repeated(repeated, [previous]))
        self.assertFalse(is_recently_repeated(repeated, [previous, "あなた: もう一度教えて"]))

    def test_does_not_retry_non_retryable_request_error(self):
        client = GeminiClient([("first", "key-a"), ("second", "key-b")], "model")
        with patch("main.requests.post", return_value=FakeResponse(400)) as post:
            with self.assertRaises(GeminiError):
                client.respond(b"image", "")

        post.assert_called_once()

    def test_gemini_tts_uses_selected_voice_and_returns_wav(self):
        wav = b"RIFFfake-wave-data"
        response = FakeResponse(
            200,
            {
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "audio",
                                "data": base64.b64encode(wav).decode("ascii"),
                            }
                        ],
                    }
                ]
            },
        )
        client = GeminiClient([("first", "key-a")], TTS_MODEL)
        with patch("main.requests.post", return_value=response) as post:
            audio = client.generate_speech("こんにちは", "Leda")

        self.assertEqual(audio, wav)
        self.assertEqual(
            post.call_args.kwargs["headers"],
            {"x-goog-api-key": "key-a"},
        )
        self.assertEqual(
            post.call_args.kwargs["json"]["generation_config"]["speech_config"],
            [{"voice": "Leda"}],
        )


if __name__ == "__main__":
    unittest.main()
