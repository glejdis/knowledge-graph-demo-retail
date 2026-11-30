from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from bootstrap.foundry_iq import documents
from bootstrap.settings import DOCUMENTS_DIR, Settings


class FakeContainer:
    def __init__(self, existing: list[str]) -> None:
        self.blobs = {name: b"old" for name in existing}
        self.deleted: list[str] = []

    def upload_blob(self, name: str, data: bytes, **_: object) -> None:
        self.blobs[name] = data

    def list_blobs(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(name=name) for name in self.blobs]

    def delete_blob(self, name: str) -> None:
        self.deleted.append(name)
        del self.blobs[name]


def test_blob_names_keep_the_folder_layout() -> None:
    names = [name for name, _ in documents.iter_documents(DOCUMENTS_DIR)]

    assert "cold-chain/logger-report-RF22-2026-11-17.md" in names
    assert "procedures/SOP-QM-014-frozen-goods-temperature-deviation.md" in names
    assert all("\\" not in name for name in names)


def test_sync_uploads_every_document_and_removes_stale_blobs(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "complaints").mkdir()
    (tmp_path / "complaints" / "a.md").write_text("# A", encoding="utf-8")
    (tmp_path / "b.md").write_text("# B", encoding="utf-8")
    container = FakeContainer(existing=["renamed-away.md"])
    service = SimpleNamespace(get_container_client=lambda _: container)
    monkeypatch.setattr(documents, "BlobServiceClient", lambda **_: service)

    uploaded = documents.sync_documents(settings, credential=object(), root=tmp_path)  # type: ignore[arg-type]

    assert uploaded == 2
    assert sorted(container.blobs) == ["b.md", "complaints/a.md"]
    assert container.deleted == ["renamed-away.md"]
