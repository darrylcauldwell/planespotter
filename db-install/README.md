# OpenSky Database Seed

An image that loads aircraft metadata from the [OpenSky Network](https://opensky-network.org/)
into a PostgreSQL database it does not run: it carries `psql`, Python and the data, not a server.

- The latest `aircraftDatabase.csv` is downloaded when the image is built.
- Its command creates the `aircraft_metadata` table if it is missing and loads the CSV into it.
- It connects with libpq's `PG*` environment variables, and a run that finds the table already
  holding data does nothing, so it can run on every start or sync.

Where it runs:

- **VCF:** the database is Data Services Manager's, and this image is the seed Job
  ([../ai/db-seed.yaml](../ai/db-seed.yaml)).
- **Docker Compose:** the `db-seed` service, against the stock `postgres:17` container
  ([../docker-compose.yaml](../docker-compose.yaml)).
- **Kubernetes:** the `postgres-seed` Job, against the stock `postgres:17` Deployment
  ([../kubernetes/database/](../kubernetes/database/)).

📦 Project Contents

- `Dockerfile` — Builds the seed image and downloads the data.
- `init.sql` — SQL schema to create the `aircraft_metadata` table.
- `seed.sh` — The image's command: runs `init.sql`, then `import.py`.
- `import.py` — Python script that imports the CSV into the database using `psycopg2` and `pandas`.

## Data Source

The metadata is pulled from the official OpenSky dataset:

📄 [Aircraft Metadata CSV](https://opensky-network.org/datasets/metadata/aircraftDatabase.csv)

Fields include:
- `icao24` (hex ID)
- `registration` (tail number)
- `model`, `manufacturername`, `typecode`
- `operator`, `operatorcallsign`, `owner`, `built`, `adsb`, `acars`, etc.


## 🐳 Build & Run

```bash
docker buildx build --platform linux/amd64,linux/arm64 -t ghcr.io/darrylcauldwell/planespotter/db-install:latest --push .

docker run -d --name postgres -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:17

docker run --rm --link postgres -e PGHOST=postgres -e PGUSER=postgres -e PGPASSWORD=postgres \
  ghcr.io/darrylcauldwell/planespotter/db-install:latest

docker exec -it postgres psql -U postgres -c "SELECT COUNT(*) FROM aircraft_metadata;"
```

## License

Data provided by OpenSky Network. Check their [Terms of Use](https://opensky-network.org/about/terms-of-use) before use in production.
