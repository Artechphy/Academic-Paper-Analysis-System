"""Immutable document store for workspace versions and their render assets."""

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import re
from threading import RLock

from pymongo import MongoClient
from pymongo.errors import BulkWriteError, DuplicateKeyError
from pymongo.write_concern import WriteConcern

from app.config import settings
from app.services.paper_service import _store

IR_HEADERS = "paper_ir_headers"
IR_PARAGRAPHS = "paper_ir_paragraphs"
ARTIFACTS = "analysis_artifacts"
RENDER_BLOCKS = "paper_render_blocks"
IR_SUMMARY_FIELDS = ("page_count", "stats", "sections", "capabilities", "is_image_only_pdf")
PREVIEW_FIELDS = ("index", "page_no", "section_key", "role", "object_kind", "bbox", "text")
BLOCK_KINDS = ("paragraph", "table", "figure", "formula")
_HASH = re.compile(r"[0-9a-f]{64}")


class DocumentStoreError(ValueError):
    """An immutable document is missing, incomplete or conflicts with a replay."""


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _content_id(prefix, digest, version="v1"):
    if not _HASH.fullmatch(digest):
        raise ValueError("Expected lowercase SHA-256")
    return f"{prefix}:{digest}:{version}"


def _asset_keys(payload):
    if not isinstance(payload, dict):
        return []
    keys = set()
    pending = [payload]
    while pending:
        part = pending.pop()
        if part.get("asset_sha256"):
            keys.add(part["asset_sha256"])
        for field in ("members", "images", "content"):
            pending.extend(part.get(field, []))
        for row in part.get("rows", []):
            pending.extend(row)
    return sorted(keys)


def _ir_digest(ir):
    # The filename belongs to the upload. Preserve the first spelling in the snapshot,
    # but allow the same binary to be uploaded under a different name.
    return _digest({key: value for key, value in ir.items() if key != "file_name"})


def _conflict(document, existing, identity_fields=()):
    if existing is not None:
        if identity_fields and all(document.get(key) == existing.get(key) for key in identity_fields):
            return
        if not identity_fields and document == existing:
            return
    raise DocumentStoreError(f"Immutable document conflict: {document['_id']}")


def render_summary(render_doc_id=None, page_count=0, pages=(), block_counts=None):
    counts = block_counts or {}
    return {"render_doc_id": render_doc_id, "page_count": page_count, "pages": list(pages),
            "block_counts": {kind: counts.get(kind, 0) for kind in BLOCK_KINDS}}


class DocumentStore:
    """Shared WORM and projection behavior. Subclasses supply collection operations."""

    def save_ir(self, sha256, document_ir_dict):
        schema = "v2" if document_ir_dict.get("file_ext") == "docx" else "v1"
        ir_id = _content_id("ir", sha256, schema)
        fingerprint = _ir_digest(document_ir_dict)
        old = self._one(IR_HEADERS, {"_id": ir_id}, ("digest",))
        if old is not None:
            _conflict({"_id": ir_id, "digest": fingerprint}, old, ("digest",))
            return ir_id
        header = {key: value for key, value in document_ir_dict.items() if key != "paragraphs"}
        paragraphs = document_ir_dict["paragraphs"]
        indices = [p["index"] for p in paragraphs]
        if any(a >= b for a, b in zip(indices, indices[1:])):
            raise DocumentStoreError("IR paragraph indices must be unique and ordered")
        self._insert_children(IR_PARAGRAPHS, [
            {**p, "_id": f"{ir_id}:{p['index']}", "ir_doc_id": ir_id} for p in paragraphs
        ])
        self._insert(IR_HEADERS, {
            "_id": ir_id, "sha256": sha256, "schema_ver": schema, "digest": fingerprint, "header": header,
            "paragraph_count": len(paragraphs),
        }, ("digest",))
        return ir_id

    def load_ir(self, ir_doc_id):
        record = self._one(IR_HEADERS, {"_id": ir_doc_id})
        if record is None:
            return None
        paragraphs = self._many(IR_PARAGRAPHS, {"ir_doc_id": ir_doc_id}, sort=("index",))
        for paragraph in paragraphs:
            paragraph.pop("_id", None)
            paragraph.pop("ir_doc_id")
        ir = record["header"] | {"paragraphs": paragraphs}
        if len(paragraphs) != record["paragraph_count"] or record["digest"] != _ir_digest(ir):
            raise DocumentStoreError(f"Incomplete immutable IR: {ir_doc_id}")
        return ir

    def load_paragraphs_preview(self, ir_doc_id):
        if self._one(IR_HEADERS, {"_id": ir_doc_id}, ("_id",)) is None:
            raise DocumentStoreError(f"IR header missing: {ir_doc_id}")
        return self._many(IR_PARAGRAPHS, {"ir_doc_id": ir_doc_id}, fields=PREVIEW_FIELDS, sort=("index",))

    def load_ir_summary(self, ir_doc_id):
        record = self._one(IR_HEADERS, {"_id": ir_doc_id}, tuple(f"header.{key}" for key in IR_SUMMARY_FIELDS))
        return record["header"] if record is not None else None

    def load_page_setups(self, ir_doc_id):
        if not ir_doc_id:
            return []
        record = self._one(IR_HEADERS, {"_id": ir_doc_id}, ("header.page_setups",))
        if record is None:
            return []
        return list((record.get("header") or {}).get("page_setups") or [])

    def save_artifact(self, version_id, workspace_id, version_no, ir_doc_id, spec_snapshot_sha256, result, *, run_id=None):
        artifact_id = f"artifact:{version_id}" + (":v2" if ir_doc_id.endswith(":v2") else "")
        if run_id is not None:
            artifact_id = f"run:{run_id}"
        artifact = dict(result)
        artifact.pop("parsed_ir", None)
        artifact.update(_id=artifact_id, version_id=str(version_id), workspace_id=str(workspace_id),
                        version_no=version_no, ir_doc_id=ir_doc_id, spec_snapshot_sha256=spec_snapshot_sha256)
        # Duration varies after a process restart. The first committed artifact retains its measured duration.
        artifact["digest"] = _digest({key: val for key, val in artifact.items() if key != "duration_ms"})
        self._insert(ARTIFACTS, artifact, ("digest",))
        return artifact_id

    def load_artifact(self, artifact_id):
        artifact = self._one(ARTIFACTS, {"_id": artifact_id})
        if artifact is None or artifact.get("digest") != _digest({
            key: value for key, value in artifact.items() if key not in {"digest", "duration_ms"}
        }):
            raise DocumentStoreError("Missing or invalid analysis artifact")
        return artifact

    def save_render_blocks(
        self,
        sha256,
        blocks,
        page_count,
        pages,
        block_counts,
        *,
        file_ext=None,
        pagination_source=None,
        preview_pdf_ready=None,
        preview_page_count=None,
        preview_paragraph_boxes=None,
    ):
        if file_ext == "docx":
            # Office availability/fonts may change the preview while the source IR stays the same.
            schema = "v2-" + _digest([
                blocks,
                bool(preview_pdf_ready),
                preview_page_count,
                preview_paragraph_boxes or {},
            ])[:16]
        elif file_ext == "pdf":
            schema = "v2"
        else:
            schema = "v1"
        render_id = _content_id("render", sha256, schema)
        summary = render_summary(render_id, page_count, pages, block_counts)
        if file_ext == "docx":
            summary["pagination_source"] = pagination_source or "flow"
            # Caption and cell indices may point to a different page than their containing block.
            summary["paragraph_pages"] = {
                str(index): b["page_no"] for b in blocks
                for index in (b.get("figure") or b.get("table") or {}).get("paragraph_indices", [b["paragraph_index"]])
            } if len(pages) > 1 else {}
            summary["preview_pdf_ready"] = bool(preview_pdf_ready)
            if preview_page_count is not None:
                summary["preview_page_count"] = int(preview_page_count)
            if preview_paragraph_boxes:
                summary["preview_paragraph_boxes"] = preview_paragraph_boxes
        fingerprint = _digest([summary, blocks])
        old = self._one(RENDER_BLOCKS, {"_id": render_id}, ("digest",))
        if old is not None:
            _conflict({"_id": render_id, "digest": fingerprint}, old, ("digest",))
            return render_id
        orders = [block["order"] for block in blocks]
        if any(a >= b for a, b in zip(orders, orders[1:])):
            raise DocumentStoreError("Render block order must be unique and increasing")
        records = []
        for block in blocks:
            key = f"{render_id}:{block['order']}"
            payload = block.get(block["kind"])
            records.append({
                **block, "_id": key, "block_id": key, "render_doc_id": render_id, "record": "block",
                # Equality on an indexed Mongo array also matches individual members.
                "asset_sha256": _asset_keys(payload),
            })
        self._insert_children(RENDER_BLOCKS, records)
        self._insert(RENDER_BLOCKS, {
            "_id": render_id, "render_doc_id": render_id, "record": "manifest", "summary": summary,
            "digest": fingerprint,
        }, ("digest",))
        return render_id

    def get_render_summary(self, render_doc_id):
        record = self._one(RENDER_BLOCKS, {"_id": render_doc_id, "record": "manifest"}, ("summary",))
        return record["summary"] if record is not None else None

    def list_render_blocks(self, render_doc_id, *, page=None, section=None, kind=None, limit=100, offset=0):
        summary = self.get_render_summary(render_doc_id)
        if summary is None:
            raise DocumentStoreError(f"Render manifest missing: {render_doc_id}")
        if page is not None and page > summary["page_count"]:
            raise ValueError("页码超出范围")
        summary.pop("pagination_source", None)
        summary.pop("paragraph_pages", None)
        summary.pop("preview_pdf_ready", None)
        summary.pop("preview_page_count", None)
        summary.pop("preview_paragraph_boxes", None)
        selector = {"render_doc_id": render_doc_id, "record": "block"}
        selector.update({key: value for key, value in (("page_no", page), ("section_key", section), ("kind", kind))
                         if value is not None})
        items = self._many(RENDER_BLOCKS, selector, sort=("order",), limit=limit, offset=offset)
        for item in items:
            for key in ("_id", "render_doc_id", "record", "asset_sha256"):
                item.pop(key, None)
        return {**summary, "page": page, "total": self._count(RENDER_BLOCKS, selector), "items": items}

    def asset_belongs_to_render(self, render_doc_id, sha256):
        if self.get_render_summary(render_doc_id) is None:
            return False
        return self._one(RENDER_BLOCKS, {"render_doc_id": render_doc_id, "record": "block",
                                         "asset_sha256": sha256}, ("_id",)) is not None

    def gc_orphan_documents(self, active_ir_ids, active_artifact_ids, active_render_ids):
        """Use committed references gathered under the workspace persistence GC lock."""
        ir_ids, artifact_ids, render_ids = map(set, (active_ir_ids, active_artifact_ids, active_render_ids))
        return {
            IR_HEADERS: self._purge(IR_HEADERS, "_id", ir_ids),
            IR_PARAGRAPHS: self._purge(IR_PARAGRAPHS, "ir_doc_id", ir_ids),
            ARTIFACTS: self._purge(ARTIFACTS, "_id", artifact_ids),
            RENDER_BLOCKS: self._purge(RENDER_BLOCKS, "render_doc_id", render_ids),
        }


class MongoDocumentStore(DocumentStore):
    def __init__(self, url, database):
        self.client = MongoClient(url, serverSelectionTimeoutMS=1200, connectTimeoutMS=1200)
        self.db = self.client.get_database(database, write_concern=WriteConcern(w="majority", j=True))
        self._init_lock = RLock()
        self._initialized = False

    def close(self):
        self.client.close()

    def ping(self):
        self.client.admin.command("ping")

    def ensure_indexes(self):
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            self.db[IR_HEADERS].create_index("sha256")
            paragraphs = self.db[IR_PARAGRAPHS]
            paragraphs.create_index([("ir_doc_id", 1), ("index", 1)], unique=True)
            paragraphs.create_index([("ir_doc_id", 1), ("page_no", 1), ("index", 1)])
            paragraphs.create_index([("ir_doc_id", 1), ("section_key", 1), ("index", 1)])
            artifacts = self.db[ARTIFACTS]
            artifacts.create_index([("workspace_id", 1), ("version_no", 1)])
            artifacts.create_index([("ir_doc_id", 1), ("spec_snapshot_sha256", 1)])
            artifacts.create_index("violations.rule_code")
            artifacts.create_index("version_id")
            render = self.db[RENDER_BLOCKS]
            render.create_index([("render_doc_id", 1), ("page_no", 1), ("order", 1)])
            render.create_index([("render_doc_id", 1), ("kind", 1), ("page_no", 1)])
            render.create_index([("render_doc_id", 1), ("section_key", 1), ("order", 1)])
            render.create_index([("render_doc_id", 1), ("asset_sha256", 1)])
            self._initialized = True

    def _collection(self, collection):
        self.ensure_indexes()
        return self.db[collection]

    def _one(self, collection, selector, fields=None):
        return self._collection(collection).find_one(selector, list(fields) if fields else None)

    def _many(self, collection, selector, *, fields=None, sort=(), limit=None, offset=0):
        cursor = self._collection(collection).find(selector, list(fields) if fields else None)
        if sort:
            cursor.sort([(field, 1) for field in sort])
        if limit is not None:
            cursor.limit(limit)
        if offset:
            cursor.skip(offset)
        return list(cursor)

    def _count(self, collection, selector):
        return self._collection(collection).count_documents(selector)

    def _insert(self, collection, document, identity_fields=()):
        container = self._collection(collection)
        try:
            container.insert_one(document)
        except DuplicateKeyError:
            _conflict(document, container.find_one({"_id": document["_id"]}), identity_fields)

    def _insert_children(self, collection, documents):
        if not documents:
            return
        container = self._collection(collection)
        try:
            container.insert_many(documents, ordered=False)
        except BulkWriteError as exc:
            errors = exc.details.get("writeErrors", ())
            if not errors or exc.details.get("writeConcernErrors") or any(e["code"] != 11000 for e in errors):
                raise
            pending = [documents[error["index"]] for error in errors]
            existing = {doc["_id"]: doc for doc in container.find({"_id": {"$in": [d["_id"] for d in pending]}})}
            for document in pending:
                _conflict(document, existing.get(document["_id"]))

    def _purge(self, collection, field, active):
        return self._collection(collection).delete_many({field: {"$nin": sorted(active)}}).deleted_count

    def aggregate_violation_stats(self, version_ids=None):
        pipeline = []
        if version_ids is not None:
            pipeline.append({"$match": {"version_id": {"$in": [str(key) for key in version_ids]}}})
        pipeline.extend([
            {"$unwind": "$violations"},
            {"$group": {
                "_id": {key: f"$violations.{key}" for key in ("rule_code", "category", "severity")},
                "violation_count": {"$sum": 1}, "versions": {"$addToSet": "$version_id"},
            }},
            {"$project": {
                "_id": 0, "rule_code": "$_id.rule_code", "category": "$_id.category", "severity": "$_id.severity",
                "violation_count": 1, "affected_version_count": {"$size": "$versions"},
            }},
            {"$sort": {"rule_code": 1, "category": 1, "severity": 1}},
        ])
        return list(self._collection(ARTIFACTS).aggregate(pipeline))


class InMemoryDocumentStore(DocumentStore):
    """Explicit offline test adapter. The application never selects it automatically."""

    def __init__(self):
        self._collections = defaultdict(dict)
        self._lock = RLock()

    @staticmethod
    def _project(row, fields):
        if not fields:
            return deepcopy(row)
        result = {}
        for field in fields:
            root, separator, key = field.partition(".")
            if root not in row:
                continue
            if not separator:
                result[root] = row[root]
            elif key in row[root]:
                result.setdefault(root, {})[key] = row[root][key]
        return deepcopy(result)

    def _many(self, collection, selector, *, fields=None, sort=(), limit=None, offset=0):
        with self._lock:
            rows = [row for row in self._collections[collection].values()
                    if all((value in row[key] if isinstance(row.get(key), list) else row.get(key) == value)
                           for key, value in selector.items())]
            if sort:
                rows.sort(key=lambda row: tuple(row[key] for key in sort))
            return [self._project(row, fields) for row in rows[offset:None if limit is None else offset + limit]]

    def _one(self, collection, selector, fields=None):
        return next(iter(self._many(collection, selector, fields=fields, limit=1)), None)

    def _count(self, collection, selector):
        return len(self._many(collection, selector, fields=("_id",)))

    def _insert(self, collection, document, identity_fields=()):
        with self._lock:
            records = self._collections[collection]
            existing = records.get(document["_id"])
            if existing is None:
                records[document["_id"]] = deepcopy(document)
            else:
                _conflict(document, existing, identity_fields)

    def _insert_children(self, collection, documents):
        for document in documents:
            self._insert(collection, document)

    def _purge(self, collection, field, active):
        with self._lock:
            records = self._collections[collection]
            missing = [key for key, row in records.items() if row[field] not in active]
            for key in missing:
                del records[key]
            return len(missing)

    def aggregate_violation_stats(self, version_ids=None):
        counts, versions = Counter(), defaultdict(set)
        active = {str(v) for v in version_ids} if version_ids is not None else None
        for artifact in self._many(ARTIFACTS, {}):
            if active is not None and artifact["version_id"] not in active:
                continue
            for finding in artifact["violations"]:
                key = tuple(finding[field] for field in ("rule_code", "category", "severity"))
                counts[key] += 1
                versions[key].add(artifact["version_id"])
        return [{"rule_code": code, "category": category, "severity": severity, "violation_count": count,
                 "affected_version_count": len(versions[code, category, severity])}
                for (code, category, severity), count in sorted(counts.items())]


def render_asset_type(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None


def save_render_asset(data: bytes) -> str:
    if not render_asset_type(data):
        raise ValueError("Render assets must be PNG or JPEG")
    digest = sha256(data).hexdigest()
    _store(data, settings.render_assets_dir / f"{digest}.png")
    return digest


def read_render_asset(sha256: str) -> tuple[bytes, str] | None:
    if not _HASH.fullmatch(sha256):
        return None
    try:
        data = (settings.render_assets_dir / f"{sha256}.png").read_bytes()
    except FileNotFoundError:
        return None
    media_type = render_asset_type(data)
    return (data, media_type) if media_type else None
