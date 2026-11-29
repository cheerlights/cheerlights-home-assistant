# /// script
# requires-python = ">=3.12"
# ///
"""Plants one bug at a time in the integration and checks the tests catch each one.

    uv run scripts/mutants.py [ha-version]

Each mutant is a (file, original, replacement) edit. The script restores the file after each run.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "custom_components" / "cheerlights"

MUTANTS = [
    (
        "follow turns on lights that are off",
        "switch.py",
        "if state is None or (only_on and state.state != STATE_ON):",
        "if state is None:",
    ),
    (
        "an own-color animation stays in CheerLights mode",
        "control.py",
        "            return effect, MODE_FUN  # asked for",
        "            return effect, mode  # asked for",
    ),
    (
        "a Bluetooth light in fun mode gets the CheerLights color",
        "bluetooth_light.py",
        "        if self.data.mode == MODE_FUN:\n            color = parse_hex",
        "        if False:\n            color = parse_hex",
    ),
    (
        "a repeated retained color counts as a new set",
        "feed.py",
        "        if self.reading is not None and self.reading.color == color:\n"
        "            self._publish_known()\n"
        "            return\n",
        "",
    ),
    ("the stale flag is inverted", "bluetooth_light.py", "age, not state.status.live)", "age, state.status.live)"),
    (
        "older Wi-Fi firmware is sent on",
        "control.py",
        "            if on:\n                on = None  # a light without on and off is always on",
        "            if on:\n                pass",
    ),
]


def main() -> int:
    version = sys.argv[1] if len(sys.argv) > 1 else "2026.10"
    survived = []
    for name, file, old, new in MUTANTS:
        path = PKG / file
        text = path.read_text(encoding="utf-8")
        assert text.count(old) == 1, f"{name}: the original is not in {file} exactly once"
        path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
        try:
            run = subprocess.run(
                ["sh", "scripts/test.sh", version, "tests/", "-q", "-x"], cwd=ROOT, capture_output=True, text=True
            )
        finally:
            path.write_text(text, encoding="utf-8", newline="\n")
        caught = run.returncode != 0
        print(f"{'caught  ' if caught else 'SURVIVED'} {name}", flush=True)
        if not caught:
            survived.append(name)
    print(f"{len(MUTANTS) - len(survived)} of {len(MUTANTS)} caught")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
