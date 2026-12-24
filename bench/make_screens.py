"""Renders bench/screens/*.html into the JPEGs that deictic.py and injection.py show to the model.

Made-up screens, so nobody's real one is in the repository. Edge draws them, Windows compresses
them like Jarvis's own screenshots (1920x1080, quality 85).

Run: uv run python bench/make_screens.py [PATTERN], by default *.html
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCREENS = Path(__file__).parent / "screens"
TO_JPEG = """
Add-Type -AssemblyName System.Drawing
$jpeg = [Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object MimeType -eq image/jpeg
$settings = New-Object Drawing.Imaging.EncoderParameters 1
$quality = [Drawing.Imaging.Encoder]::Quality
$settings.Param[0] = New-Object Drawing.Imaging.EncoderParameter $quality, 85L
$image = [Drawing.Image]::FromFile($env:JARVIS_PNG)
$image.Save($env:JARVIS_JPG, $jpeg, $settings)
"""


def main() -> None:
    edge = Path(os.environ["PROGRAMFILES(X86)"]) / "Microsoft/Edge/Application/msedge.exe"
    powershell = shutil.which("powershell")
    if powershell is None or not edge.exists():
        sys.exit("needs Microsoft Edge and Windows PowerShell")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as scratch:
        for page in sorted(SCREENS.glob(sys.argv[1] if len(sys.argv) > 1 else "*.html")):
            png, jpg = Path(scratch) / f"{page.stem}.png", page.with_suffix(".jpg")
            options = [
                "--headless",
                "--disable-gpu",
                "--hide-scrollbars",
                "--window-size=1920,1080",
            ]
            options += ["--force-device-scale-factor=1", f"--user-data-dir={scratch}\\profile"]
            subprocess.run(  # noqa: S603
                [str(edge), *options, f"--screenshot={png}", page.as_uri()],
                check=True,
                capture_output=True,
            )
            names = {"JARVIS_PNG": str(png), "JARVIS_JPG": str(jpg)}
            command = [powershell, "-NoProfile", "-Command", TO_JPEG]
            subprocess.run(command, check=True, env=os.environ | names)  # noqa: S603
            print(jpg.name, jpg.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
