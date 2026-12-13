"""Workers AI contract and fail-safe behavior, using only local response fixtures."""

import io
import json
import os
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.content_validation import ValidationError, validate_paper
from scripts.update_library import AIEnricher, Topic, main, paper_from_entry
from test_update_library import make_entry


ACCOUNT = "ab" * 16
TOKEN = "fake-token-for-offline-tests"
TOPIC = Topic("active", "主动学习", 'all:"active learning"', ("active learning",))
CARD = {
    "titleZh": "如何比较标注预算",
    "summary": "作者比较了相同标注量下的选样方法。",
    "relevance": "有助于区分选样与训练的作用。",
    "readingHint": "初始化标签是否计入预算？",
    "tags": ["标注预算", "主动学习"],
    "priority": "focus",
}


def completion(card, finish="stop"):
    choice = {"finish_reason": finish, "message": {"content": json.dumps(card)}}
    return io.BytesIO(json.dumps({"choices": [choice]}).encode())


class WorkersAITests(unittest.TestCase):
    def setUp(self):
        self.opener = Mock()
        self.warnings = []
        self.client = AIEnricher(
            account_id=ACCOUNT, api_key=TOKEN, opener=self.opener, warn=self.warnings.append
        )

    def test_no_legacy_or_partial_configuration_can_send_requests(self):
        legacy = {"AI_API_KEY": TOKEN, "AI_BASE_URL": "https://example.org", "AI_MODEL": "other"}
        for account, token in (("", ""), ("", TOKEN), (ACCOUNT, ""), ("../invalid", TOKEN),
                               (ACCOUNT, "token\ninjection")):
            with self.subTest(account=account), patch.dict(os.environ, legacy, clear=True):
                os.environ.update(CLOUDFLARE_ACCOUNT_ID=account, CLOUDFLARE_API_TOKEN=token)
                client = AIEnricher(opener=self.opener, warn=self.warnings.append)
                self.assertFalse(client.enabled)
                self.assertIsNone(client.enrich(make_entry(), TOPIC, 10))
        self.opener.assert_not_called()
        self.assertNotIn(TOKEN, str(self.warnings))

    def test_fixed_provider_exact_public_inputs_and_attribution(self):
        self.opener.return_value = completion(dict(CARD, paperUrl="https://example.org"))
        source = make_entry()
        with patch.dict(os.environ, {
            "CLOUDFLARE_API_TOKEN": TOKEN, "CLOUDFLARE_ACCOUNT_ID": ACCOUNT,
            "AI_BASE_URL": "https://example.org", "AI_MODEL": "ignored",
        }, clear=True):
            paper = paper_from_entry(source, TOPIC, 10, AIEnricher(opener=self.opener))
        self.opener.assert_called_once()
        request = self.opener.call_args.args[0]
        self.assertEqual(request.full_url,
                         f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/ai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer " + TOKEN)
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "@cf/openai/gpt-oss-120b")
        self.assertLessEqual(payload["max_tokens"], 4096)
        self.assertFalse(payload["stream"])
        self.assertEqual(json.loads(payload["messages"][1]["content"]),
                         {"title": source.title, "abstract": source.summary})
        self.assertEqual(paper["analysisModel"], payload["model"])
        self.assertEqual(paper["analysisUpdatedAt"], paper["updatedAt"])
        self.assertEqual(paper["paperUrl"], source.paper_url)
        self.assertEqual(paper["abstract"], source.summary)
        self.assertEqual(paper["summary"], CARD["summary"])
        validate_paper(paper, "paper")
        for secret in (ACCOUNT, TOKEN):
            self.assertNotIn(secret, request.data.decode())
            self.assertNotIn(secret, json.dumps(paper))
        with self.assertRaises(ValidationError):
            validate_paper(dict(paper, analysisStatus="metadata-only"), "paper")

    def test_quota_and_permission_errors_stop_this_run_without_printing_secrets(self):
        for code in (401, 402, 403, 429):
            with self.subTest(code=code):
                opener = Mock(side_effect=urllib.error.HTTPError(
                    "https://example.org/" + ACCOUNT, code, TOKEN, {}, io.BytesIO(TOKEN.encode())
                ))
                ai = AIEnricher(account_id=ACCOUNT, api_key=TOKEN, opener=opener, warn=self.warnings.append)
                for _ in range(2):
                    self.assertIsNone(ai.enrich(make_entry(), TOPIC, 10))
                self.assertTrue(ai.halted)
                opener.assert_called_once()
        self.assertNotIn(ACCOUNT, str(self.warnings))
        self.assertNotIn(TOKEN, str(self.warnings))

    def test_incomplete_untrusted_or_oversized_results_keep_the_abstract(self):
        for response in (
            completion(CARD, "length"),
            completion(dict(CARD, titleZh="English only")),
            completion(dict(CARD, tags=["https://example.org"])),
            completion(dict(CARD, relevance="未提供参考文献[1]")),
            completion(dict(CARD, summary="不允许输出" + TOKEN)),
            completion(dict(CARD, summary="不允许输出" + ACCOUNT)),
            completion(dict(CARD, readingHint="查" * 1001)),
        ):
            self.opener.return_value = response
            paper = paper_from_entry(make_entry(), TOPIC, 10, self.client)
            self.assertEqual(paper["analysisStatus"], "metadata-only")
            self.assertEqual(paper["summary"], paper["abstract"])
            self.assertNotIn("analysisModel", paper)
        self.assertNotIn(TOKEN, str(self.warnings))
        self.assertNotIn(ACCOUNT, str(self.warnings))
        self.assertFalse(self.client.halted)

    def test_large_abstract_never_submitted(self):
        self.assertIsNone(self.client.enrich(make_entry(summary="x" * 6001), TOPIC, 10))
        self.opener.assert_not_called()

    def test_diagnostic_uses_only_one_abstract_and_never_writes_or_prints_credentials(self):
        client = AIEnricher(account_id="", api_key="")
        raw = paper_from_entry(make_entry(), TOPIC, 10, client)
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as directory, redirect_stdout(output), redirect_stderr(output):
            path = Path(directory) / "library.json"
            original = json.dumps({"papers": [raw, raw]})
            path.write_text(original)
            args = ["--data-root", directory, "--check-ai"]
            with patch("scripts.update_library.AIEnricher", return_value=client):
                self.assertEqual(main(args), 1)
            self.opener.return_value = completion(CARD)
            with patch("scripts.update_library.AIEnricher", return_value=self.client):
                self.assertEqual(main(args), 0)
            self.opener.assert_called_once()
            self.assertEqual(path.read_text(), original)
            self.assertEqual(list(path.parent.iterdir()), [path])
        self.assertNotIn(TOKEN, output.getvalue())
        self.assertNotIn(ACCOUNT, output.getvalue())
        self.assertNotIn(CARD["summary"], output.getvalue())

    def test_preserves_percentage_points_instead_of_relative_gain(self):
        entry = make_entry(summary="A gain of 4.2 percentage points.")
        self.opener.return_value = completion(dict(CARD, summary="作者报告提高了 4.2% 点。"))
        self.assertIsNone(self.client.enrich(entry, TOPIC, 10))
        self.opener.return_value = completion(dict(CARD, summary="作者报告提高了 4.2 个百分点。"))
        self.assertIsNotNone(self.client.enrich(entry, TOPIC, 10))

    def test_repair_only_explicit_relative_gains_without_another_request(self):
        entry = make_entry(summary=r"Error falls by 22.0% on average and by 11.5\% on task B.")
        self.opener.return_value = completion(dict(
            CARD, summary="误差平均降低22.0百分点。", relevance="任务 B 降低 11.5 个百分点。"
        ))
        result = self.client.enrich(entry, TOPIC, 10)
        self.assertEqual(result["summary"], "误差平均降低22.0%。")
        self.assertEqual(result["relevance"], "任务 B 降低 11.5%。")
        self.opener.assert_called_once()

    def test_mixed_units_keep_correct_values_and_reject_swaps(self):
        entry = make_entry(summary="A gain of 4.2 percentage points with 20% of labels.")
        for sentence in ["提高 4.2%，标注 20%。", "提高 4.2 个百分点，标注 20 个百分点。"]:
            self.opener.return_value = completion(dict(CARD, summary=sentence))
            self.assertIsNone(self.client.enrich(entry, TOPIC, 10))
        sentence = "提高 4.2 个百分点，标注 20%。"
        self.opener.return_value = completion(dict(CARD, summary=sentence))
        self.assertEqual(self.client.enrich(entry, TOPIC, 10)["summary"], sentence)
