-- ЗАПРОС С ПАРАМЕТРОМ (arg1): таксопарки по части названия
-- Использование: psql -d taxi -v arg1='Cab' -f helper/find-company.sql

\echo '=== ТАКСОПАРКИ, В НАЗВАНИИ КОТОРЫХ ЕСТЬ: ' :arg1 ' ==='
SELECT Т.код, Т.название, COUNT(П.код_поездки) AS поездок
FROM ТАКСОПАРКИ Т
LEFT JOIN ПОЕЗДКИ П ON П.таксопарк = Т.код
WHERE Т.название ILIKE CONCAT('%', replace(replace(replace(:'arg1', '!', '!!'), '%', '!%'), '_', '!_'), '%') ESCAPE '!'
GROUP BY Т.код, Т.название
ORDER BY поездок DESC;
