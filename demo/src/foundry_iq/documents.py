"""Upload the synthetic documents to the blob container that the knowledge sources read from."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

from azure.core.credentials import TokenCredential
from azure.storage.blob import BlobServiceClient, ContentSettings

from bootstrap.retry import retry_on_authorization
from bootstrap.settings import Settings

log = logging.getLogger("bootstrap")

CONTENT_TYPE = "text/markdown; charset=utf-8"


def iter_documents(root: Path) -> Iterator[tuple[str, Path]]:
    """Yield (blob name, file) for every Markdown document below `root`; blob names keep the folder layout."""
    for path in sorted(root.rglob("*.md")):
        yield path.relative_to(root).as_posix(), path


def sync_documents(settings: Settings, credential: TokenCredential, root: Path) -> int:
    """Make the blob container match the local documents. Returns the number of uploaded documents.

    Blobs that no longer exist locally are removed; blob soft delete keeps them recoverable for 7 days.
    """
    service = BlobServiceClient(
        account_url=f"https://{settings.storage_account_name}.blob.core.windows.net",
        credential=credential,
    )
    container = service.get_container_client(settings.storage_container)

    documents = dict(iter_documents(root))
    for name, path in documents.items():
        retry_on_authorization(
            lambda name=name, path=path: container.upload_blob(
                name,
                path.read_bytes(),
                overwrite=True,
                content_settings=ContentSettings(content_type=CONTENT_TYPE),
            ),
            what=f"upload {name}",
        )
    log.info("  uploaded %d documents to container '%s'", len(documents), settings.storage_container)

    stale = [blob.name for blob in container.list_blobs() if blob.name not in documents]
    for name in stale:
        container.delete_blob(name)
    if stale:
        log.info("  removed %d stale blobs: %s", len(stale), ", ".join(stale))
    return len(documents)
