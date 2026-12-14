"""Tests for shared tool path helpers."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from coding_agent.tools.path_utils import (
    is_within_base,
    resolve_path,
    validate_target,
)


class PathUtilsTests(unittest.TestCase):
    def test_resolve_path_relative_to_base(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            resolved = resolve_path("src/app.py", base=temp_dir)
            self.assertTrue(resolved.is_absolute())
            self.assertEqual(resolved, (Path(temp_dir) / "src" / "app.py").resolve())

    def test_resolve_path_absolute_ignores_base(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "app.py"
            self.assertEqual(
                resolve_path(target, base=Path(temp_dir) / "sub"), target.resolve()
            )

    def test_validate_target_accepts_inside_and_rejects_outside(self) -> None:
        with (
            tempfile.TemporaryDirectory() as temp_dir,
            tempfile.TemporaryDirectory() as outside_dir,
        ):
            base = Path(temp_dir).resolve()
            inside = resolve_path("app.py", base=base)
            self.assertIsNone(validate_target(inside, base))
            self.assertTrue(is_within_base(inside, base))

            outside = resolve_path("secret.txt", base=Path(outside_dir).resolve())
            error = validate_target(outside, base)
            self.assertIsNotNone(error)
            self.assertIn("outside the approved project", error)
            self.assertFalse(is_within_base(outside, base))

            self.assertIsNotNone(validate_target(inside, None))


if __name__ == "__main__":
    unittest.main()
