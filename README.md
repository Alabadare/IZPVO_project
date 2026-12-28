# HealthDoc, Phase 1

## Run
    docker compose up -d --build
Open http://localhost:8080/docs to upload, list and download. Storage console: http://localhost:9001.

## The files
**docker-compose.yml** describes the whole system.
- `mongo1-3` form the replica set `rs0`. `x-mongo` and `x-api` avoid repeating settings.
- `mongo-init` runs once and joins the three nodes. If the set already exists it does nothing.
- `storage` is the S3-compatible object store for the files.
- `api1-3` are identical. Only `api1` builds the image; the others reuse it.
- `k6` starts only when asked (`profiles: [test]`).
- Named volumes keep data when containers are recreated.

**.env** holds addresses and passwords, so code and configuration stay separate (12-factor). These are demo passwords.

**app/Dockerfile** builds the API image. Requirements are copied first so Docker caches the install step when only code changes.

**app/requirements.txt** pins library versions so every build is the same.

**app/main.py** is the API.
- `w="majority"`: an acknowledged write survives the loss of the primary.
- `prepare()` creates the unique index and the bucket. All three instances may run it safely.
- `lifespan` waits for MongoDB and storage instead of crashing at startup.
- `upload` stores the file, then the metadata. A crash between the two leaves only an unused file. A duplicate returns 200 with the existing ID.
- `download` streams in 64 KB pieces so responses are not built up in memory. Upload does read the whole file (limit 25 MB).
- The `X-Instance` header shows which instance answered.
- MongoDB errors become 503.

**nginx/nginx.conf** is the load balancer. `least_conn` picks the least busy instance, `resolve` follows containers that get a new address, and a failed connection is tried on another instance. Nginx does not resend an upload that already reached an instance.

**tests/load.js** ramps to 200 virtual users reading the filtered list.

**tests/concurrency.py** sends 20 identical uploads at once. The unique index, not application code, guarantees one record.

## Tests
Load (note requests per second, p95 and failures; watch `docker stats` meanwhile):

    docker compose run --rm k6

Concurrency:

    docker compose cp tests/concurrency.py api1:/tmp/
    docker compose exec api1 python /tmp/concurrency.py

Failover (start the load test, find the primary, stop it, then start it again):

    docker compose exec mongo1 mongosh --quiet --eval "rs.status().members.forEach(m => print(m.name, m.stateStr))"
    docker compose stop mongo1
    docker compose start mongo1

Replace `mongo1` in `stop` and `start` with the actual primary. If it is `mongo1`, run the status command from `mongo2` afterwards.

## Suggested commits (split them between you)
1. Compose with MongoDB replica set and storage, `.env`
2. API and Dockerfile
3. Nginx and three instances
4. Tests, with your measured results added here
