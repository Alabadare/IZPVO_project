"""Usage: index_test.py seed | drop | create"""
import os
import random
import sys
import uuid
from datetime import datetime, timedelta, timezone

from pymongo import MongoClient

documents = MongoClient(os.environ["MONGO_URL"]).get_default_database().documents
CATEGORIES = ["diabetes", "nutrition", "cardiology", "vaccination", "dengue", "obesity"]
KEYS = [("category", 1), ("year", 1), ("uploaded_at", -1)]
action = sys.argv[1]

if action == "seed":
    now = datetime.now(timezone.utc)
    for _ in range(20):
        documents.insert_many([{
            "sha256": uuid.uuid4().hex, "title": "Synthetic study", "authors": ["Seed"],
            "year": random.randint(2000, 2026), "category": random.choice(CATEGORIES),
            "keywords": [], "status": "indexed", "synthetic": True,
            "content_type": "text/plain", "size_bytes": 0, "schema_version": 1,
            "uploaded_at": now - timedelta(seconds=random.randint(0, 10**8)),
        } for _ in range(10_000)])
elif action == "drop" and "browse_idx" in documents.index_information():
    documents.drop_index("browse_idx")
elif action == "create":
    documents.create_index(KEYS, name="browse_idx")


def stages(plan):
    plan = plan.get("queryPlan", plan)
    rest = stages(plan["inputStage"]) if "inputStage" in plan else []
    return [plan["stage"]] + rest


result = (documents.find({"category": "diabetes", "year": 2024})
          .sort("uploaded_at", -1).limit(20).explain())
stats = result["executionStats"]
print("records:", documents.estimated_document_count())
print("plan:", " <- ".join(stages(result["queryPlanner"]["winningPlan"])))
print("documents examined:", stats["totalDocsExamined"])
print("execution time (ms):", stats["executionTimeMillis"])
