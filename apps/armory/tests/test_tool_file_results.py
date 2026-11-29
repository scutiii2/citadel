"""Model-facing file results must not expose internal signed links."""
import pytest

from src.capabilities.pdf_merger import tool as pdf
from src.capabilities.media_downloader import tool as media
from src.capabilities.files import tool as files
from src.capabilities.pdf_merger.contract import MergePlan, MergeToolResult, ListFilesResult, LinkedFileInfo, InspectResult
from src.capabilities.media_downloader.contract import StatusToolResult, PackageToolResult, ListPackagesResult
from src.capabilities.media_downloader.utils.models import FileInfo, JobStatus, PackageInfo
from src.capabilities.files.contract import FilesResult, FileEntry

URL = "http://127.0.0.1:29600/files/id/download?exp=1&sig=secret"


@pytest.mark.asyncio
async def test_pdf_and_files_tools_strip_urls_without_mutating_domain(monkeypatch):
    entry = LinkedFileInfo(file_id="f_1", name="a.pdf", kind="pdf", pages=1, size=1, expires_at=100, download_url=URL)
    listing = ListFilesResult(files=[entry], message="ok")
    inspect = InspectResult(files=[entry], failed=[], message="ok")
    merge = MergeToolResult(file_id="f_2", name="out.pdf", pages=1, size=1, expires_at=100, download_url=URL, message="link")
    monkeypatch.setattr(pdf.domain.desk, "list_files", lambda: listing)
    monkeypatch.setattr(pdf.domain.desk, "inspect_files", lambda _: inspect)
    monkeypatch.setattr(pdf.domain.desk, "merge", lambda _: merge)
    account_entry = FileEntry(**entry.model_dump())
    account_files = FilesResult(files=[account_entry], message="ok")
    monkeypatch.setattr(files.domain.desk, "list_files", lambda: account_files)
    monkeypatch.setattr(files.domain.desk, "inspect", lambda _: account_files)
    results = [await pdf.tool_pdf_listFiles(), await pdf.tool_pdf_inspect("f_1"),
               await pdf.tool_pdf_merge(MergePlan.model_validate({"segments": [{"file_id": "f_1"}]})),
               await files.tool_files_list(), await files.tool_files_inspect("f_1")]
    assert all("download_url" not in str(result) and URL not in str(result) for result in results)
    assert entry.download_url == merge.download_url == account_entry.download_url == URL
    assert results[2]["expires_at"] == 100
    assert results[2]["expires_at_utc"] == "1970-01-01 00:01 UTC"
    assert results[0]["files"][0]["expires_at_utc"] == "1970-01-01 00:01 UTC"


@pytest.mark.asyncio
async def test_media_tools_strip_nested_urls(monkeypatch):
    file = FileInfo(file_id="f_1", name="a.mp4", kind="video", mime="video/mp4", size=1, expires_at=100, download_url=URL)
    status = JobStatus(job_id="j", state="done", file=file)
    package = PackageInfo(package_id="p", name="group", status=status)
    monkeypatch.setattr(media.domain.desk, "status", lambda _: StatusToolResult(**status.model_dump(), message="ok"))
    monkeypatch.setattr(media.domain.desk, "list_files", lambda: __import__("src.capabilities.media_downloader.contract", fromlist=["ListFilesResult"]).ListFilesResult(files=[file], message="link"))
    monkeypatch.setattr(media.domain.desk, "package_action", lambda *args: PackageToolResult(package=package, message="ok"))
    monkeypatch.setattr(media.domain.desk, "list_packages", lambda _: ListPackagesResult(packages=[package], message="link"))
    results = [await media.tool_media_status("j"), await media.tool_media_listFiles(),
               await media.tool_media_package("create"), await media.tool_media_packages()]
    assert all("download_url" not in str(result) and URL not in str(result) for result in results)
    assert file.download_url == URL
