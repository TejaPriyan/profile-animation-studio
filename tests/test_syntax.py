import os
import py_compile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestProfileAnimationStudio(unittest.TestCase):
    def test_scripts_compile(self):
        py_compile.compile(str(ROOT / "ANI.PY"), doraise=True)
        py_compile.compile(str(ROOT / "scripts" / "build_site.py"), doraise=True)

    def test_examples_exist(self):
        for rel in [
            "examples/demo_astronaut_matrix.gif",
            "examples/demo_wolf_braille.gif",
            "examples/demo_portrait_crt.gif",
            "examples/demo_tp_drones.mp4",
        ]:
            self.assertTrue(os.path.isfile(ROOT / rel), f"Missing demo asset: {rel}")


if __name__ == "__main__":
    unittest.main()
