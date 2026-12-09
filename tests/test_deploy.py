import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


class DeployFilesTest(unittest.TestCase):
    def test_vercelignore_keeps_every_runtime_file(self):
        runtime = ["index.py", "requirements.txt", ".python-version"]
        runtime += [f"ags_scraper/{p.name}" for p in (ROOT / "ags_scraper").glob("*.py")]
        ignored = subprocess.run(
            ["git", "-c", "core.excludesFile=.vercelignore", "check-ignore", "--no-index", *runtime],
            cwd=ROOT, capture_output=True, text=True,
        ).stdout.split()
        self.assertEqual(ignored, [])


if __name__ == "__main__":
    unittest.main()
