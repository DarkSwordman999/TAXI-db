-- Быстрый поиск района по названию
-- Использование: psql -d taxi -v arg1='Park' -f helper/find-area.sql
-- или: ./help.sh helper/find-area.sql Park

SELECT код, название, широта, долгота
FROM РАЙОНЫ
WHERE название ILIKE CONCAT('%', replace(replace(replace(:'arg1', '!', '!!'), '%', '!%'), '_', '!_'), '%') ESCAPE '!'
ORDER BY название;
