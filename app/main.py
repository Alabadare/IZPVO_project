"""HealthDoc API. Stateless: all data lives in MongoDB and object storage."""
import hashlib
import io
import os
import socket
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import quote

from bson import ObjectId
from fastapi import FastAPI, Form, HTTPException, Response, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from minio import Minio
from minio.error import S3Error
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError

BUCKET = "documents"
TYPES = {".pdf": "application/pdf", ".txt": "text/plain"}

# A write counts only once a majority of the replica set has it.
client = MongoClient(os.environ["MONGO_URL"], w="majority", wTimeoutMS=5000)
documents = client.get_default_database().documents
s3 = Minio(os.environ["S3_ENDPOINT"], access_key=os.environ["MINIO_ROOT_USER"],
           secret_key=os.environ["MINIO_ROOT_PASSWORD"], secure=False)


def prepare():
    documents.create_index("sha256", unique=True)
    if not s3.bucket_exists(BUCKET):
        try:
            s3.make_bucket(BUCKET)
        except S3Error as e:  # another instance created it first
            if e.code != "BucketAlreadyOwnedByYou":
                raise


@asynccontextmanager
async def lifespan(app):
    for _ in range(30):
        try:
            prepare()
            break
        except Exception as e:
            print("waiting for dependencies:", e, flush=True)
            time.sleep(2)
    else:
        raise RuntimeError("database or storage not reachable")
    yield


app = FastAPI(title="HealthDoc", lifespan=lifespan)


@app.middleware("http")
async def add_instance_header(request, call_next):
    response = await call_next(request)
    response.headers["X-Instance"] = socket.gethostname()  # shows load balancing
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


# Plain "def" endpoints run in a thread pool, so blocking drivers are fine.
@app.post("/documents", status_code=201)
def upload(response: Response, file: UploadFile, title: str = Form(),
           author: str = Form(), year: int = Form(), category: str = Form(),
           keywords: str = Form("")):
    extension = os.path.splitext(file.filename or "")[1].lower()
    if extension not in TYPES:
        raise HTTPException(415, "Only PDF and TXT files are accepted")
    data = file.file.read()
    digest = hashlib.sha256(data).hexdigest()

    # 1. File first. The key is the content hash, so a retry is harmless.
    s3.put_object(BUCKET, digest, io.BytesIO(data), len(data),
                  content_type=TYPES[extension])
    # 2. Then metadata. The document exists only once this succeeds.
    doc = {"sha256": digest, "title": title, "authors": [author], "year": year,
           "category": category.strip().lower(),
           "keywords": [k.strip() for k in keywords.split(",") if k.strip()],
           "content_type": TYPES[extension], "size_bytes": len(data),
           "status": "stored", "uploaded_at": datetime.now(timezone.utc),
           "schema_version": 1}
    try:
        documents.insert_one(doc)
    except DuplicateKeyError:
        response.status_code = 200
        doc = documents.find_one({"sha256": digest})
    return {"id": str(doc["_id"])}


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
