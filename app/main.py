"""HealthDoc API. Stateless: all data lives in the backing services."""
import hashlib
import io
import os
import socket
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import quote

from bson import ObjectId
from elasticsearch import ApiError, TransportError
from fastapi import FastAPI, Form, HTTPException, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from minio.error import S3Error
from pymongo.errors import DuplicateKeyError, PyMongoError

from common import BUCKET, INDEX, documents, es, publish, s3

TYPES = {".pdf": "application/pdf", ".txt": "text/plain"}


def prepare():
    documents.create_index("sha256", unique=True)
    documents.create_index([("category", 1), ("year", 1), ("uploaded_at", -1)],
                           name="browse_idx")
    documents.create_index([("status", 1), ("uploaded_at", 1)])  # used by sweeper
    # Schema evolution: Phase 1 records still have to be indexed.
    documents.update_many({"status": "stored"}, {"$set": {"status": "pending"}})
    if not s3.bucket_exists(BUCKET):
        try:
            s3.make_bucket(BUCKET)
        except S3Error as e:
            if e.code != "BucketAlreadyOwnedByYou":
                raise


@asynccontextmanager
async def lifespan(app):
    for _ in range(30):
        try:
            prepare()
            break
        except Exception as e:
            print("waiting for dependencies:", e)
            time.sleep(2)
    else:
        raise RuntimeError("database or storage not reachable")
    yield


app = FastAPI(title="HealthDoc", lifespan=lifespan)


@app.middleware("http")
async def add_instance_header(request, call_next):
    response = await call_next(request)
    response.headers["X-Instance"] = socket.gethostname()
    return response


@app.exception_handler(PyMongoError)
def database_unavailable(request, exc):
    return JSONResponse({"detail": "Database temporarily unavailable"}, status_code=503)


def public(doc):
    doc["id"] = str(doc.pop("_id"))
    return doc


def find_doc(doc_id):
    if ObjectId.is_valid(doc_id):
        doc = documents.find_one({"_id": ObjectId(doc_id)})
        if doc:
            return doc
    raise HTTPException(404, "Document not found")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/documents", status_code=202)
def upload(response: Response, file: UploadFile, title: str = Form(),
           author: str = Form(), year: int = Form(), category: str = Form(),
           keywords: str = Form("")):
    extension = os.path.splitext(file.filename or "")[1].lower()
    if extension not in TYPES:
        raise HTTPException(415, "Only PDF and TXT files are accepted")
    data = file.file.read()
    digest = hashlib.sha256(data).hexdigest()
    s3.put_object(BUCKET, digest, io.BytesIO(data), len(data),
                  content_type=TYPES[extension])
    doc = {"sha256": digest, "title": title, "authors": [author], "year": year,
           "category": category.strip().lower(),
           "keywords": [k.strip() for k in keywords.split(",") if k.strip()],
           "content_type": TYPES[extension], "size_bytes": len(data),
           "status": "pending", "uploaded_at": datetime.now(timezone.utc),
           "schema_version": 1}
    try:
        documents.insert_one(doc)
    except DuplicateKeyError:
        response.status_code = 200
        return {"id": str(documents.find_one({"sha256": digest})["_id"])}
    try:
        publish(str(doc["_id"]))
    except Exception as e:  # the sweeper will publish it later
        print("publish failed:", repr(e))
    return {"id": str(doc["_id"])}


@app.get("/search")
def search(q: str, category: str | None = None, year: int | None = None):
    filters = []
    if category:
        filters.append({"term": {"category": category.strip().lower()}})
    if year:
        filters.append({"term": {"year": year}})
    query = {"bool": {"filter": filters, "must": {"multi_match": {
        "query": q, "fields": ["title^3", "keywords^2", "content"]}}}}
    try:
        result = es.search(index=INDEX, query=query, size=20,
                           source_excludes=["content"])
    except (ApiError, TransportError):
        raise HTTPException(503, "Search is temporarily unavailable")
    return [{"id": h["_id"], "score": h["_score"], **h["_source"]}
            for h in result["hits"]["hits"]]


@app.get("/documents")
def list_documents(category: str | None = None, year: int | None = None,
                   limit: int = 20):
    query = {}
    if category:
        query["category"] = category.strip().lower()
    if year:
        query["year"] = year
    limit = max(1, min(limit, 100))
    return [public(d) for d in documents.find(query).sort("uploaded_at", -1).limit(limit)]


@app.get("/documents/{doc_id}")
def get_document(doc_id: str):
    return public(find_doc(doc_id))


@app.get("/documents/{doc_id}/download")
def download(doc_id: str):
    doc = find_doc(doc_id)
    obj = s3.get_object(BUCKET, doc["sha256"])

    def stream():
        try:
            yield from obj.stream(64 * 1024)
        finally:
            obj.close()
            obj.release_conn()

    extension = ".pdf" if doc["content_type"] == "application/pdf" else ".txt"
    name = quote(doc["title"], safe="") + extension
    return StreamingResponse(stream(), media_type=doc["content_type"], headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{name}"})
