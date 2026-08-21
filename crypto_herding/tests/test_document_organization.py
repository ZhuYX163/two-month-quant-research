import unittest
from pathlib import Path


class DocumentOrganizationTests(unittest.TestCase):
    def test_generated_documents_are_grouped_by_role(self):
        crypto_dir = Path(__file__).resolve().parents[1]
        audit_names = {
            "coinmetrics_community_feasibility_audit.md",
            "coinmetrics_universe_audit_2018_2026.md",
            "crypto_daily_model_input_audit.md",
            "crypto_returns_dispersion_audit.md",
        }
        reproduce_names = {
            "REPRODUCE.md",
            "UNIVERSE_REPRODUCE.md",
            "DAILY_MODEL_INPUT_REPRODUCE.md",
            "RETURNS_DISPERSION_REPRODUCE.md",
        }

        for name in audit_names:
            self.assertTrue((crypto_dir / "docs" / "audits" / name).is_file())
            self.assertFalse((crypto_dir / name).exists())

        for name in reproduce_names:
            self.assertTrue((crypto_dir / "docs" / "reproduce" / name).is_file())
            self.assertFalse((crypto_dir / name).exists())


if __name__ == "__main__":
    unittest.main()
