# OpenSky PostgreSQL Container

A Docker image with a PostgreSQL 17 database preloaded with aircraft metadata from the [OpenSky Network](https://opensky-network.org/).

It automates the process of:
- Downloading the latest `aircraftDatabase.csv` when the image is built
- Creating a PostgreSQL table for aircraft metadata
- Loading the CSV into the database at container initialization

On VCF the database is Data Services Manager's, and this image runs only as a seed Job
([../ai/db-seed.yaml](../ai/db-seed.yaml)) for the schema, data file and import script it carries:
`import.py` connects with libpq's `PG*` environment variables, and a run that finds the table
already holding data does nothing.

📦 Project Contents

- `Dockerfile` — Builds a PostgreSQL image and loads data.
- `init.sql` — SQL schema to create the `aircraft_metadata` table.
- `import-data.sh` — Runs `import.py` at the container's first start.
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

docker pull ghcr.io/darrylcauldwell/planespotter/db-install:latest

docker run -d --name planespotter-db -p 5432:5432 ghcr.io/darrylcauldwell/planespotter/db-install:latest

docker exec -it planespotter-db /usr/bin/psql -U postgres -c "SELECT COUNT(*) FROM aircraft_metadata;"
```

## License

Data provided by OpenSky Network. Check their [Terms of Use](https://opensky-network.org/about/terms-of-use) before use in production.
