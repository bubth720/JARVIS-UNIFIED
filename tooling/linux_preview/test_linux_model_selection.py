"""Launcher tests only: java is simulated, no native engine or model is loaded."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
MODELS = {
    value["id"]: value for value in json.loads(
        (HERE.parents[1] / "modules/interface/labs/v3/sources.json").read_text()
    )["models"]
}


class LaunchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.env = os.environ.copy()
        for key in ("JARVIS_LINUX_CPU_PROFILE", "JARVIS_LINUX_MODEL", "JARVIS_LINUX_BUILD_DIR"):
            self.env.pop(key, None)
        self.env.update(JAVA_HOME=str(root / "jdk"), XDG_CACHE_HOME=str(root / "cache"))
        java = root / "jdk/bin/java"
        java.parent.mkdir(parents=True)
        java.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
        java.chmod(0o700)
        for directory in ("jarvis-linux-preview", "jarvis-linux-preview-portable"):
            path = root / "cache" / directory
            (path / "native").mkdir(parents=True)
            (path / "native/libjarvis_llm_a02.so").touch()
            owner = path / "classes/fr/jarvis/llm/a02"
            owner.mkdir(parents=True)
            for name in ("LinuxPreview", "LinuxConversation"):
                (owner / f"{name}.class").touch()

    def launch(self, mode, **values):
        return subprocess.run(
            ["bash", str(HERE / "jarvis-linux"), mode, "model.gguf"],
            env=self.env | values, text=True, capture_output=True, timeout=5,
        )

    def assertModel(self, result, profile, model, entry):
        self.assertEqual(result.returncode, 0, result.stderr)
        args = result.stdout.splitlines()
        pinned = MODELS[f"qwen3-{model}-q4_k_m-unsloth"]
        self.assertIn(f"/{profile}/native", result.stdout)
        self.assertEqual(args[-4:], [entry, "model.gguf", str(pinned["bytes"]), pinned["sha256"]])
        # The engine must be told the size class of the pinned model (0.6B was refused before this declaration).
        self.assertIn("-Djarvis.model.profile=" + ("small" if model == "0.6b" else "standard"), args)

    def test_default_preserves_1p7b(self):
        self.assertModel(self.launch("ask"), "jarvis-linux-preview", "1.7b", "fr.jarvis.llm.a02.LinuxPreview")

    def test_portable_0p6b(self):
        self.assertModel(self.launch("chat", JARVIS_LINUX_CPU_PROFILE="portable",
                                     JARVIS_LINUX_MODEL="0.6b"),
                         "jarvis-linux-preview-portable", "0.6b", "fr.jarvis.llm.a02.LinuxConversation")

    def test_unknown_options_are_rejected(self):
        for key in ("JARVIS_LINUX_CPU_PROFILE", "JARVIS_LINUX_MODEL"):
            result = self.launch("ask", **{key: "unknown"})
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
