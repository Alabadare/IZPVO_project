"""Upload the same file 20 times at once. Exactly one record must result."""
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

CONTENT = f"concurrency test {uuid.uuid4()}".encode()  # new file on every run


def upload(_):
    r = httpx.post("http://nginx/documents", timeout=30,
                   files={"file": ("test.txt", CONTENT)},
                   data={"title": "Test", "author": "Tester", "year": "2024",
                         "category": "diabetes"})
    return r.status_code, r.json().get("id")


with ThreadPoolExecutor(max_workers=20) as pool:
    results = list(pool.map(upload, range(20)))

codes = Counter(code for code, _ in results)
ids = {doc_id for _, doc_id in results}
print("status codes:", dict(codes), "| distinct ids:", len(ids))
assert codes == {201: 1, 200: 19} and len(ids) == 1, "FAILED"
print("PASSED")
