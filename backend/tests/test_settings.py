# -*- coding: utf-8 -*-
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import settings


class SettingsTests(unittest.TestCase):
    def test_load_dotenv_parses_comments_quotes_and_plain_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "# comment\n"
                "ELK_REASONER_JAR=D:\\tools\\elk.jar\n"
                "FRAC_LLM_BASE_URL=\"https://api.example.com/v1\"\n"
                "EMPTY_VALUE=\n",
                encoding="utf-8",
            )
            vals = settings.load_dotenv([env_file])
            self.assertEqual(vals["ELK_REASONER_JAR"], "D:\\tools\\elk.jar")
            self.assertEqual(vals["FRAC_LLM_BASE_URL"], "https://api.example.com/v1")
            self.assertNotIn("EMPTY_VALUE", vals)

    def test_embedding_config_does_not_reuse_llm_api_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "llm_config.json"
            cfg.write_text(
                '{"api_key":"sk-llm","base_url":"https://llm.example.com",'
                '"model":"llm-model",'
                '"embedding_api_key":"sk-emb","embedding_base_url":"https://emb.example.com",'
                '"embedding_model":"emb-model"}',
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"FRAC_DATA_DIR": tmp}, clear=True), mock.patch.object(
                settings, "_DOTENV", {}
            ):
                llm_key, llm_base, llm_model = settings.llm_config()
                emb_key, emb_base, emb_model = settings.embedding_config()
        self.assertEqual(llm_key, "sk-llm")
        self.assertEqual(emb_key, "sk-emb")
        self.assertNotEqual(emb_key, llm_key)
        self.assertEqual(emb_base, "https://emb.example.com")
        self.assertEqual(emb_model, "emb-model")

    def test_reasoner_jar_env_prefers_new_name(self):
        with mock.patch.dict(
            os.environ,
            {"ELK_REASONER_JAR": "C:\\new\\elk.jar", "FRAC_REASONER_JAR_ELK": "C:\\old\\elk.jar"},
            clear=True,
        ):
            self.assertEqual(settings.reasoner_jar_env("elk"), "C:\\new\\elk.jar")

    def test_reasoner_jar_env_falls_back_to_legacy_name(self):
        with mock.patch.dict(os.environ, {"FRAC_REASONER_JAR_ELK": "C:\\old\\elk.jar"}, clear=True):
            self.assertEqual(settings.reasoner_jar_env("elk"), "C:\\old\\elk.jar")


if __name__ == "__main__":
    unittest.main()
