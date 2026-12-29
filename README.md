# HealthDoc

**Author:** Alaba Gabriel Dare
**Course:** IPVO Practical Assignment 2026/27

HealthDoc is a data-intensive web application for uploading, storing and searching health-related documents, including research papers, public health reports and prevention guidelines.

## Architecture

```mermaid
flowchart TD
    C[Client] --> N[Nginx load balancer]
    N --> A["FastAPI x3"]
    A -->|files| S[(Silo object storage)]
    A -->|metadata| M[(MongoDB replica set)]
    A -->|document ID| Q[RabbitMQ]
    A -->|search| E[(Elasticsearch)]
    Q --> W[Worker]
    W -->|read file| S
    W -->|index text| E
    W -->|set status| M
    P[Sweeper] -->|find pending| M
    P -->|republish| Q
```

MongoDB and Silo object storage are the source of truth. Elasticsearch contains a derived search index that can be rebuilt from the stored documents.

## Features and implementation status

| Phase | Features                                                                        | Status                 |
| ----- | ------------------------------------------------------------------------------- | ---------------------- |
| 1     | Upload, list, view and download documents; load balancing; database replication | Implemented and tested |
| 2     | Full-text search, background processing, MongoDB index performance evaluation   | Implemented and tested |
| 3     | Search and download analytics using Spark, monitoring and logging               | Planned                |

## Technologies

| Technology         | Purpose                                                      |
| ------------------ | ------------------------------------------------------------ |
| Python and FastAPI | Application API                                              |
| Nginx              | Load balancing using `least_conn` across three API instances |
| MongoDB            | Document metadata and three-node replica set                 |
| Silo               | S3-compatible object storage                                 |
| Elasticsearch      | Full-text document search                                    |
| RabbitMQ           | Background processing message queue                          |
| Docker Compose     | Running and managing services                                |
| k6                 | Load testing                                                 |

## Running the project

Docker Desktop is required. Approximately 6 GB of memory is recommended for the full Phase 2 setup.

```bash
git clone https://github.com/Alabadare/IZPVO_project.git
cd IZPVO_project

docker compose build api1
docker compose up -d
```

### Service addresses

| Address                                                  | Purpose                       |
| -------------------------------------------------------- | ----------------------------- |
| [http://localhost:8080/docs](http://localhost:8080/docs) | FastAPI Swagger documentation |
| [http://localhost:15672](http://localhost:15672)         | RabbitMQ management dashboard |
| [http://localhost:9001](http://localhost:9001)           | Silo storage console          |

The credentials in the local `.env` file are for demonstration purposes only.

To stop the services:

```bash
docker compose down
```

To stop the services and delete their persistent volumes:

```bash
docker compose down -v
```

**Warning:** Using `-v` deletes the stored application data.

## API endpoints

| Method and path                | Purpose                                                  |
| ------------------------------ | -------------------------------------------------------- |
| `POST /documents`              | Upload a PDF or TXT file with metadata                   |
| `GET /documents`               | List documents and filter by category and year           |
| `GET /documents/{id}`          | Retrieve document metadata and processing status         |
| `GET /documents/{id}/download` | Download the stored document                             |
| `GET /search?q=`               | Full-text search with optional category and year filters |

A new upload returns HTTP `202` and is processed asynchronously. Uploading the same file again returns HTTP `200` with the existing document ID.

## Reliability

- A unique index on the file's SHA-256 hash prevents duplicate document records.
- Files are stored in object storage, while their metadata is stored in MongoDB.
- MongoDB writes use `w: majority`.
- If queueing or indexing fails, the document can remain in the `pending` state.
- The sweeper periodically checks pending documents and republishes them for processing.
- Elasticsearch uses the document ID as its index ID, making repeated processing of the same document harmless.
- MongoDB replication provides database failover.

## Project structure

```text
docker-compose.yml   Service definitions
.env                 Local environment configuration
app/                 API, worker, sweeper and shared connections
nginx/nginx.conf     Nginx load balancer configuration
tests/               Load, concurrency and index performance tests
PHASE2.md            Phase 2 implementation and testing instructions
README.md            Main project documentation
```

## Tests

### Concurrency test

The concurrency test sends 20 simultaneous upload requests for the same file.

```bash
docker compose cp tests/concurrency.py api1:/tmp/
docker compose exec api1 python /tmp/concurrency.py
```

**Result:**

```text
status codes: {200: 19, 202: 1} | distinct ids: 1

PASSED
```

Only one document record was created despite the simultaneous requests.

### Load testing

```bash
docker compose run --rm k6
```

The Phase 1 load test was performed locally on a MacBook Air, including a database primary failure scenario.

### Phase 1 performance results

| Measure              | Normal run | MongoDB primary killed |
| -------------------- | ---------: | ---------------------: |
| Requests             |    312,290 |                289,812 |
| Requests per second  |      1,735 |                  1,610 |
| Median response time |      48 ms |                  45 ms |
| p95 response time    |     117 ms |                 111 ms |
| Slowest response     |     607 ms |                10.04 s |
| Failed requests      |         0% |                     0% |

These results were obtained with a relatively empty database and a load test focused on reading data.

## Phase 2 performance results

The Phase 2 index performance test used approximately 200,000 synthetic MongoDB records. The query was measured with and without the compound index.

| Measure              |   Without index |             With index |
| -------------------- | --------------: | ---------------------: |
| Query plan           | SORT ← COLLSCAN | LIMIT ← FETCH ← IXSCAN |
| Documents examined   |         200,005 |                     20 |
| Query execution time |        1,244 ms |                  33 ms |
| k6 p95 response time |          7.31 s |               70.69 ms |
| Requests per second  |            8.97 |               1,175.32 |

The index reduced the number of documents examined from 200,005 to 20.

The k6 benchmark also showed a substantial improvement in browsing performance after the index was recreated.

**k6 test configuration:** 50 virtual users for one minute.

These measurements represent the local test environment and are not production performance guarantees.

### Phase 2 recovery test

The recovery test checked the behaviour of the application when Elasticsearch was unavailable.

1. Elasticsearch was stopped.
2. A new document was uploaded successfully.
3. Searching while Elasticsearch was unavailable returned HTTP `503`.
4. Elasticsearch was restarted.
5. The cluster recovered and became healthy.
6. The previously uploaded document became searchable.

This demonstrated that document uploads and search indexing are decoupled, allowing pending documents to be processed after Elasticsearch recovery.

## Limitations

- No user authentication or encryption is implemented.
- Nginx, Elasticsearch, RabbitMQ and Silo each run as a single instance.
- Scanned PDFs without an extractable text layer are not searchable by their content.
- The application is a working academic prototype, not a production-ready healthcare document management system.

## Future development

Phase 3 is planned to introduce:

- Search and download analytics using Apache Spark.
- Monitoring and performance visualisation.
- Centralised logging.

These additions will improve system observability, analytics and maintainability.
