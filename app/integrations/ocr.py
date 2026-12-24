"""Optional OCR integrations for scanned PDFs and images."""

import shutil
import subprocess
from pathlib import Path

from app.core.errors import OCRError


class TesseractOCR:
    def __init__(self, executable: str = "tesseract") -> None:
        self.executable = executable

    def extract_text(self, image_path: Path) -> str:
        executable = shutil.which(self.executable)
        if executable is None:
            raise OCRError("Tesseract OCR is not installed or is not on PATH.")
        try:
            result = subprocess.run(
                [executable, str(image_path), "stdout"],
                check=True,
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
            raise OCRError("Tesseract OCR failed to extract text.") from error
        return result.stdout.strip()
