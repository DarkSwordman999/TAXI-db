-- Compare date indexes on a temporary copy; never change the working table.
\set ON_ERROR_STOP on
\timing off
BEGIN;
CREATE TEMP TABLE taxi_brin_bench AS SELECT * FROM ПОЕЗДКИ;
ANALYZE taxi_brin_bench;
SELECT count(*) AS rides, sum(стоимость) AS meter_revenue
FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
\echo ==== sequential scan ====
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
\echo ==== BRIN ====
CREATE INDEX taxi_brin_idx ON taxi_brin_bench USING BRIN(дата) WITH (pages_per_range=64);
ANALYZE taxi_brin_bench;
SELECT pg_relation_size('taxi_brin_idx') AS brin_bytes;
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
DROP INDEX taxi_brin_idx;
\echo ==== B-tree ====
CREATE INDEX taxi_btree_idx ON taxi_brin_bench(дата);
ANALYZE taxi_brin_bench;
SELECT pg_relation_size('taxi_btree_idx') AS btree_bytes;
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
EXPLAIN (ANALYZE, BUFFERS) SELECT count(*),sum(стоимость) FROM taxi_brin_bench WHERE дата >= '2026-03-15' AND дата < '2026-03-16';
ROLLBACK;
