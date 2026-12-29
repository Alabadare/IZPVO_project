# HealthDoc, Phase 2

## Install
Give Docker Desktop 6 GB of memory first (Settings > Resources). Then, in the project folder:

    docker compose build api1
    docker compose up -d

## New and changed files
- **docker-compose.yml**: adds Elasticsearch, RabbitMQ, a worker and a sweeper, and caps log size. Elasticsearch security and the disk threshold are off for local use only.
- **.env**: addresses and demo passwords for the new services.
- **app/requirements.txt**: adds the Elasticsearch, RabbitMQ and PDF libraries.
- **app/common.py**: connections used by all three programs. `publish` waits for the broker to confirm a persistent message.
- **app/main.py**: upload now saves the record as `pending`, queues it and returns 202 without waiting for indexing. If queueing fails the upload still succeeds. Adds `/search` (title counts 3x, keywords 2x) and the browsing index.
- **app/worker.py**: one message at a time: read the file, extract text, index it, mark it `indexed`. It acknowledges even after a temporary error, because MongoDB still says `pending`.
- **app/sweeper.py**: every 30 s republishes records pending for over 60 s. A document may be processed twice, which is harmless because the Elasticsearch ID is the document ID.
- **tests/index_test.py**: creates fake records and shows the query plan with or without the index.
- **tests/concurrency.py**: now expects 202 instead of 201.

## Check search
At http://localhost:8080/docs upload a new file, wait a few seconds and use `GET /search`.
Queue dashboard: http://localhost:15672 (healthdoc / healthdoc123).

## Check recovery
    docker compose stop elasticsearch
    (upload a new file: it still succeeds, search returns 503)
    docker compose start elasticsearch
Within about two minutes the file is searchable.

## Concurrency
    docker compose cp tests/concurrency.py api1:/tmp/
    docker compose exec api1 python /tmp/concurrency.py

## Index measurement
    docker compose cp tests/index_test.py api1:/tmp/
    docker compose exec api1 python /tmp/index_test.py seed      (once: adds 200,000 records)
    docker compose exec api1 python /tmp/index_test.py drop
    docker compose run --rm k6 run --vus 50 --duration 1m /tests/load.js
    docker compose exec api1 python /tmp/index_test.py create
    docker compose run --rm k6 run --vus 50 --duration 1m /tests/load.js

Screenshot all four results. Do not restart the API between `drop` and the first k6 run, because startup recreates the index.
Fake records have no files, so do not try to download them.

## Commits
    git add docker-compose.yml .env
    git commit -m "Phase 2: add Elasticsearch and RabbitMQ"
    git add app
    git commit -m "Phase 2: background indexing and search"
    git add tests PHASE2.md
    git commit -m "Phase 2: recovery, concurrency and index tests"
    git tag phase-2
    git push origin main phase-2
