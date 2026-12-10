\set ON_ERROR_STOP on
\encoding UTF8
BEGIN;
-- Use an isolated copy with the same rows and no indexes.
CREATE TEMP TABLE benchmark_rides ON COMMIT DROP AS SELECT * FROM public."ПОЕЗДКИ";
ANALYZE benchmark_rides;
SELECT count(*) AS source_rows FROM benchmark_rides;

\echo === Without the date index ===
SELECT 'EXPLAIN (ANALYZE, BUFFERS) ' || query
FROM generate_series(1, 6), (VALUES ($sql$
    SELECT count(*) AS rides, sum(стоимость) AS fare
    FROM benchmark_rides
    WHERE дата >= TIMESTAMP '2026-03-15' AND дата < TIMESTAMP '2026-03-16'
$sql$)) AS benchmark(query)
\gexec

CREATE INDEX benchmark_rides_date_idx ON benchmark_rides (дата);
\echo === With the date index ===
SELECT 'EXPLAIN (ANALYZE, BUFFERS) ' || query
FROM generate_series(1, 6), (VALUES ($sql$
    SELECT count(*) AS rides, sum(стоимость) AS fare
    FROM benchmark_rides
    WHERE дата >= TIMESTAMP '2026-03-15' AND дата < TIMESTAMP '2026-03-16'
$sql$)) AS benchmark(query)
\gexec

SELECT count(*) AS rides, sum(стоимость) AS fare
FROM benchmark_rides
WHERE дата >= TIMESTAMP '2026-03-15' AND дата < TIMESTAMP '2026-03-16';
ROLLBACK;
