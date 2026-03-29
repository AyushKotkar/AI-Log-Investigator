"""Tests for ingestion (zip extraction)."""
import zipfile
import pytest
from pathlib import Path
from app.ingestion.extractor import ZipExtractor


@pytest.fixture
def simple_zip(tmp_path):
    """Create a zip with a few log files."""
    log1 = tmp_path / "app.log"
    log1.write_text("2024-01-15 INFO [Service] started\n2024-01-15 ERROR [Service] failed\n")
    log2 = tmp_path / "system.log"
    log2.write_text("Jan 15 10:00:00 server kernel: OOM killer invoked\n")

    zip_path = tmp_path / "support.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.write(log1, "app.log")
        zf.write(log2, "system.log")
    return zip_path


@pytest.fixture
def nested_zip(tmp_path):
    """Create a zip with a nested zip inside."""
    inner_log = tmp_path / "inner.log"
    inner_log.write_text("CRITICAL inner service crash\n")

    inner_zip = tmp_path / "inner.zip"
    with zipfile.ZipFile(inner_zip, "w") as zf:
        zf.write(inner_log, "inner.log")

    outer_log = tmp_path / "outer.log"
    outer_log.write_text("ERROR outer service timeout\n")

    outer_zip = tmp_path / "outer.zip"
    with zipfile.ZipFile(outer_zip, "w") as zf:
        zf.write(inner_zip, "inner.zip")
        zf.write(outer_log, "outer.log")
    return outer_zip


def test_simple_extraction(simple_zip, tmp_path):
    extractor = ZipExtractor(work_dir=tmp_path / "work")
    files = extractor.extract(simple_zip, session_id="s1")
    assert len(files) == 2
    exts = {f.suffix for f in files}
    assert ".log" in exts


def test_nested_extraction(nested_zip, tmp_path):
    extractor = ZipExtractor(work_dir=tmp_path / "work")
    files = extractor.extract(nested_zip, session_id="s2")
    # Should find outer.log and inner.log
    names = [f.name for f in files]
    assert "outer.log" in names
    assert "inner.log" in names


def test_cleanup(simple_zip, tmp_path):
    extractor = ZipExtractor(work_dir=tmp_path / "work")
    extractor.extract(simple_zip, session_id="cleanup_test")
    extractor.cleanup("cleanup_test")
    assert not (tmp_path / "work" / "cleanup_test").exists()
