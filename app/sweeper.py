"""Republishes documents that have been pending for too long."""
import os
import time
from datetime import datetime, timedelta, timezone

from common import documents, publish

AFTER = timedelta(seconds=int(os.getenv("SWEEP_AFTER_SECONDS", "300")))

while True:
    try:
        cutoff = datetime.now(timezone.utc) - AFTER
        query = {"status": "pending", "uploaded_at": {"$lt": cutoff}}
        for doc in documents.find(query).limit(100):
            publish(str(doc["_id"]))
            print("republished", doc["_id"])
    except Exception as e:
        print("sweep failed:", repr(e))
    time.sleep(30)
