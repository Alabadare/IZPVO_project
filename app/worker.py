"""Takes document IDs from the queue, extracts the text and indexes it."""
import io

from bson import ObjectId
from pypdf import PdfReader

from common import BUCKET, INDEX, QUEUE, documents, es, rabbit, s3


def ensure_index():
    if not es.indices.exists(index=INDEX):
        text = {"type": "text"}
        es.indices.create(index=INDEX, settings={"number_of_replicas": 0}, mappings={
            "properties": {"title": text, "authors": text, "keywords": text,
                           "content": text, "category": {"type": "keyword"},
                           "year": {"type": "integer"}}})


def extract_text(data, content_type):
    if content_type == "application/pdf":
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    return data.decode("utf-8", errors="replace")


def set_status(doc, status):
    documents.update_one({"_id": doc["_id"]}, {"$set": {"status": status}})
    print(status, doc["_id"])


def process(doc):
    ensure_index()
    obj = s3.get_object(BUCKET, doc["sha256"])
    try:
        data = obj.read()
    finally:
        obj.close()
        obj.release_conn()
    try:
        content = extract_text(data, doc["content_type"])
    except Exception as e:  # broken file: retrying will not help
        print("cannot read file:", e)
        set_status(doc, "failed")
        return
    fields = ("title", "authors", "keywords", "category", "year")
    body = {k: doc[k] for k in fields} | {"content": content}
    es.index(index=INDEX, id=str(doc["_id"]), document=body)  # same ID: safe to repeat
    set_status(doc, "indexed")


def handle(channel, method, properties, body):
    try:
        doc = documents.find_one({"_id": ObjectId(body.decode()), "status": "pending"})
        if doc:
            process(doc)
    except Exception as e:  # temporary: stays pending, the sweeper retries
        print("temporary failure:", repr(e))
    channel.basic_ack(method.delivery_tag)


channel = rabbit().channel()
channel.queue_declare(QUEUE, durable=True)
channel.basic_qos(prefetch_count=1)
channel.basic_consume(QUEUE, handle)
print("worker ready")
channel.start_consuming()
