-- Sample BI queries for the Sakila Rental Data Warehouse

-- 1. Revenue by month
SELECT
    d.year_number,
    d.month_number,
    d.month_name,
    ROUND(SUM(fp.payment_amount), 2) AS total_revenue,
    COUNT(*) AS payment_transactions
FROM fact_payment fp
JOIN dim_date d ON fp.payment_date_key = d.date_key
GROUP BY d.year_number, d.month_number, d.month_name
ORDER BY d.year_number, d.month_number;

-- 2. Top rented films
SELECT
    f.title,
    COUNT(*) AS total_rentals
FROM fact_rental fr
JOIN dim_film f ON fr.film_key = f.film_key
GROUP BY f.title
ORDER BY total_rentals DESC
LIMIT 20;

-- 3. Late rental rate
SELECT
    ROUND(100.0 * SUM(is_late) / COUNT(*), 2) AS late_rental_rate_percent,
    SUM(is_late) AS late_rentals,
    COUNT(*) AS total_rentals
FROM fact_rental;

-- 4. Store performance: revenue and rentals by store
SELECT
    s.store_id,
    s.city,
    s.country,
    COUNT(DISTINCT fr.rental_fact_key) AS rentals,
    ROUND(SUM(fp.payment_amount), 2) AS revenue
FROM dim_store s
LEFT JOIN fact_rental fr ON s.store_key = fr.store_key
LEFT JOIN fact_payment fp ON fr.rental_fact_key = fp.rental_fact_key
GROUP BY s.store_id, s.city, s.country
ORDER BY revenue DESC;

-- 5. Customer rental behavior
SELECT
    c.customer_id,
    c.full_name,
    c.city,
    c.country,
    COUNT(fr.rental_fact_key) AS rental_count,
    ROUND(SUM(fp.payment_amount), 2) AS lifetime_value
FROM dim_customer c
LEFT JOIN fact_rental fr ON c.customer_key = fr.customer_key
LEFT JOIN fact_payment fp ON fr.rental_fact_key = fp.rental_fact_key
GROUP BY c.customer_id, c.full_name, c.city, c.country
ORDER BY lifetime_value DESC
LIMIT 20;

-- 6. Film category revenue
SELECT
    cat.category_name,
    ROUND(SUM(fp.payment_amount), 2) AS revenue,
    COUNT(DISTINCT fr.rental_fact_key) AS rentals
FROM fact_payment fp
JOIN fact_rental fr ON fp.rental_fact_key = fr.rental_fact_key
JOIN bridge_film_category bfc ON fr.film_key = bfc.film_key
JOIN dim_category cat ON bfc.category_key = cat.category_key
GROUP BY cat.category_name
ORDER BY revenue DESC;

-- 7. Staff payment performance
SELECT
    st.staff_id,
    st.full_name,
    COUNT(fp.payment_fact_key) AS payments_processed,
    ROUND(SUM(fp.payment_amount), 2) AS revenue_processed
FROM fact_payment fp
JOIN dim_staff st ON fp.staff_key = st.staff_key
GROUP BY st.staff_id, st.full_name
ORDER BY revenue_processed DESC;

-- 8. Inventory availability by store
SELECT
    s.store_id,
    s.city,
    f.title,
    fis.inventory_count
FROM fact_inventory_snapshot fis
JOIN dim_store s ON fis.store_key = s.store_key
JOIN dim_film f ON fis.film_key = f.film_key
ORDER BY s.store_id, fis.inventory_count DESC, f.title;
