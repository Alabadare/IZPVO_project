"""Connections shared by the API, the worker and the sweeper."""
import os

import pika
from elasticsearch import Elasticsearch
from minio import Minio
from pymongo import MongoClient

BUCKET = "documents"
INDEX = "documents"
QUEUE = "process-document"

client = MongoClient(os.environ["MONGO_URL"], w="majority", wTimeoutMS=5000)
documents = client.get_default_database().documents
s3 = Minio(os.environ["S3_ENDPOINT"], access_key=os.environ["MINIO_ROOT_USER"],
           secret_key=os.environ["MINIO_ROOT_PASSWORD"], secure=False)
es = Elasticsearch(os.environ["ES_URL"], request_timeout=10, max_retries=1)


def rabbit():
    params = pika.URLParameters(os.environ["RABBIT_URL"])
    params.heartbeat = 600  # large PDFs can take a while to process
    params.socket_timeout = 3
    return pika.BlockingConnection(params)


def publish(doc_id):
    """Put a document ID on the durable queue and wait for the broker to confirm."""
    with rabbit() as connection:
        channel = connection.channel()
        channel.queue_declare(QUEUE, durable=True)
        channel.confirm_delivery()
        channel.basic_publish("", QUEUE, doc_id, pika.BasicProperties(delivery_mode=2))
