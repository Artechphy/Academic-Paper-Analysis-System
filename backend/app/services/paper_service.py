"""Store uploads by content hash and create a separate paper for each file name."""

from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from app.config import settings
from app.db.models import Paper


def upload_name(filename: str | None) -> str:
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    if len(name) > 255 or "\x00" in name:
        raise ValueError("文件名无效或超过 255 个字符")
    if Path(name).suffix.lower() not in {".docx", ".pdf"}:
        raise ValueError("文件扩展名须为 .docx 或 .pdf")
    return name


def _store(data: bytes, target: Path) -> None:
    directory = target.parent
    directory.mkdir(parents=True, exist_ok=True)
    if not target.is_file():
        # Publish a complete file atomically. A simultaneous upload may publish it first.
        with NamedTemporaryFile(dir=directory, prefix=".upload-", delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                target.hardlink_to(temporary)
            except FileExistsError:
                if not target.is_file():
                    raise
            finally:
                temporary.unlink()


def store_paper(data: bytes, filename: str, *, version_id: UUID | None = None) -> Paper:
    digest = sha256(data).hexdigest()
    directory = settings.storage_dir.resolve()
    # A version owns its file, so a rolled-back upload cannot delete another upload's bytes.
    path = directory / "versions" / version_id.hex if version_id else directory / digest
    _store(data, path)
    return Paper(
        file_name=filename,
        file_ext=Path(filename).suffix[1:].lower(),
        file_size=len(data),
        sha256=digest,
        storage_path=str(path),
        parse_status="failed",
    )
