"""LibreOffice headless DOCX/PDF conversion integration."""

import shutil
import subprocess
from pathlib import Path

from app.core.errors import LibreOfficeError


class LibreOfficeConverter:
    def __init__(self, binary_path: str = "soffice", timeout_seconds: int = 120) -> None:
        self.binary_path = binary_path
        self.timeout_seconds = timeout_seconds

    def convert_docx_to_pdf(self, docx_path: Path, output_directory: Path) -> Path:
        executable = shutil.which(self.binary_path) or self.binary_path
        output_directory.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(
                [
                    executable,
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(output_directory),
                    str(docx_path),
                ],
                check=True,
                capture_output=True,
                timeout=self.timeout_seconds,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
            raise LibreOfficeError("LibreOffice could not convert the DOCX to PDF.") from error

        output = output_directory / f"{docx_path.stem}.pdf"
        if not output.is_file():
            raise LibreOfficeError("LibreOffice did not produce the expected PDF output.")
        return output
