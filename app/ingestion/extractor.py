"""
Recursive zip extractor.
Handles nested archives, encoding issues, and large files.
"""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path
from typing import List, Optional
from uuid import uuid4

from app.utils.logger import get_logger

logger = get_logger("ingestion.extractor")

SUPPORTED_ARCHIVE_EXTENSIONS = {".zip"}
LOG_EXTENSIONS = {".log", ".txt", ".json", ".csv", ".out", ".err", ".trace"}


class ZipExtractor:
    """Recursively extracts zip files and returns a flat list of extracted paths."""

    def __init__(self, work_dir: Optional[Path] = None) -> None:
        self.work_dir = work_dir or Path("tmp_extracted")

    def extract(self, zip_path: Path, session_id: Optional[str] = None) -> List[Path]:
        """
        Entry point: extract all files from the given zip, including nested zips.

        Returns a flat list of all non-archive file paths extracted.
        """
        session_id = session_id or str(uuid4())
        session_dir = self.work_dir / session_id
        session_dir.mkdir(parents=True, exist_ok=True)

        logger.info(f"Starting extraction: {zip_path} → {session_dir}")
        extracted: List[Path] = []
        self._extract_recursive(zip_path, session_dir, extracted, depth=0)

        useful = [p for p in extracted if p.suffix.lower() in LOG_EXTENSIONS]
        logger.info(
            f"Extraction complete. Total files: {len(extracted)} | Log files: {len(useful)}"
        )
        return useful

    def _extract_recursive(
        self, zip_path: Path, dest: Path, collected: List[Path], depth: int
    ) -> None:
        if depth > 10:
            logger.warning(f"Max recursion depth reached at {zip_path}. Skipping.")
            return

        if not zipfile.is_zipfile(zip_path):
            logger.debug(f"Not a valid zip: {zip_path}")
            return

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for member in zf.infolist():
                    try:
                        # Sanitize path to prevent zip-slip
                        member_path = dest / Path(member.filename).name
                        extracted_path = zf.extract(member, path=dest)
                        extracted_path = Path(extracted_path)

                        if extracted_path.is_dir():
                            continue

                        ext = extracted_path.suffix.lower()
                        if ext in SUPPORTED_ARCHIVE_EXTENSIONS:
                            # Recurse into nested archive
                            nested_dir = extracted_path.parent / extracted_path.stem
                            nested_dir.mkdir(parents=True, exist_ok=True)
                            self._extract_recursive(
                                extracted_path, nested_dir, collected, depth + 1
                            )
                        else:
                            collected.append(extracted_path)
                    except Exception as e:
                        logger.warning(f"  Skipping member {member.filename}: {e}")
        except zipfile.BadZipFile as e:
            logger.error(f"Bad zip file {zip_path}: {e}")
        except Exception as e:
            logger.error(f"Unexpected error extracting {zip_path}: {e}")

    def cleanup(self, session_id: str) -> None:
        """Remove extracted files for a session."""
        session_dir = self.work_dir / session_id
        if session_dir.exists():
            shutil.rmtree(session_dir)
            logger.info(f"Cleaned up {session_dir}")
