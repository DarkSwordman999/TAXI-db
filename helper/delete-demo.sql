-- Быстрое удаление водителя
-- Использование: psql -d taxi -v driver_id=30 -f helper/delete-demo.sql
-- или: ./help.sh delete-demo 30

-- значение по умолчанию: код из arg1 (./help.sh файл.sql код) или 1
\if :{?driver_id}
\elif :{?arg1}
    \set driver_id :arg1
\else
    \set driver_id 1
\endif

BEGIN;

\echo '=== ДО DELETE ==='
SELECT код, taxi_id FROM ВОДИТЕЛИ WHERE код = :'driver_id'::integer;
SELECT COUNT(*) AS поездок_водителя FROM ПОЕЗДКИ WHERE водитель = :'driver_id'::integer;

DELETE FROM ПОЕЗДКИ WHERE водитель = :'driver_id'::integer;
DELETE FROM ВОДИТЕЛИ WHERE код = :'driver_id'::integer;

\echo '=== ПОСЛЕ DELETE ==='
SELECT код, taxi_id FROM ВОДИТЕЛИ WHERE код = :'driver_id'::integer;
SELECT COUNT(*) AS поездок_водителя FROM ПОЕЗДКИ WHERE водитель = :'driver_id'::integer;

-- Демонстрация: изменения откатываются, чтобы повторный запуск
-- не портил базу. Чтобы сохранить их, замените ROLLBACK на COMMIT.
ROLLBACK;
