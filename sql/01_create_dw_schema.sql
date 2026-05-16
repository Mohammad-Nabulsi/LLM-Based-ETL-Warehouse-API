-- Sakila Rental Data Warehouse Schema
-- Target engine: SQLite 3
-- Run order: dimensions -> bridges -> facts -> audit tables.

PRAGMA foreign_keys = OFF;

DROP TABLE IF EXISTS etl_quality_checks;
DROP TABLE IF EXISTS etl_audit_run;
DROP TABLE IF EXISTS fact_payment;
DROP TABLE IF EXISTS fact_rental;
DROP TABLE IF EXISTS fact_inventory_snapshot;
DROP TABLE IF EXISTS bridge_film_actor;
DROP TABLE IF EXISTS bridge_film_category;
DROP TABLE IF EXISTS dim_language;
DROP TABLE IF EXISTS dim_category;
DROP TABLE IF EXISTS dim_actor;
DROP TABLE IF EXISTS dim_film;
DROP TABLE IF EXISTS dim_store;
DROP TABLE IF EXISTS dim_staff;
DROP TABLE IF EXISTS dim_customer;
DROP TABLE IF EXISTS dim_date;

PRAGMA foreign_keys = ON;

CREATE TABLE dim_date (
    date_key INTEGER PRIMARY KEY,              -- YYYYMMDD
    full_date TEXT NOT NULL UNIQUE,            -- ISO date: YYYY-MM-DD
    day_of_month INTEGER NOT NULL,
    month_number INTEGER NOT NULL,
    month_name TEXT NOT NULL,
    quarter_number INTEGER NOT NULL,
    year_number INTEGER NOT NULL,
    week_of_year INTEGER NOT NULL,
    day_name TEXT NOT NULL,
    is_weekend INTEGER NOT NULL CHECK (is_weekend IN (0, 1))
);

CREATE TABLE dim_customer (
    customer_key INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL UNIQUE,
    first_name TEXT,
    last_name TEXT,
    full_name TEXT,
    email TEXT,
    active INTEGER,
    create_date TEXT,
    address TEXT,
    address2 TEXT,
    district TEXT,
    city TEXT,
    country TEXT,
    postal_code TEXT,
    phone TEXT,
    last_update TEXT
);

CREATE TABLE dim_staff (
    staff_key INTEGER PRIMARY KEY,
    staff_id INTEGER NOT NULL UNIQUE,
    first_name TEXT,
    last_name TEXT,
    full_name TEXT,
    email TEXT,
    username TEXT,
    active INTEGER,
    store_id INTEGER,
    address TEXT,
    address2 TEXT,
    district TEXT,
    city TEXT,
    country TEXT,
    postal_code TEXT,
    phone TEXT,
    last_update TEXT
);

CREATE TABLE dim_store (
    store_key INTEGER PRIMARY KEY,
    store_id INTEGER NOT NULL UNIQUE,
    manager_staff_id INTEGER,
    address TEXT,
    address2 TEXT,
    district TEXT,
    city TEXT,
    country TEXT,
    postal_code TEXT,
    phone TEXT,
    last_update TEXT
);

CREATE TABLE dim_language (
    language_key INTEGER PRIMARY KEY,
    language_id INTEGER NOT NULL UNIQUE,
    language_name TEXT NOT NULL,
    last_update TEXT
);

CREATE TABLE dim_film (
    film_key INTEGER PRIMARY KEY,
    film_id INTEGER NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT,
    release_year INTEGER,
    language_key INTEGER,
    language_id INTEGER,
    language_name TEXT,
    original_language_id INTEGER,
    rental_duration INTEGER,
    rental_rate REAL,
    length INTEGER,
    replacement_cost REAL,
    rating TEXT,
    special_features TEXT,
    last_update TEXT,
    FOREIGN KEY (language_key) REFERENCES dim_language(language_key)
);

CREATE TABLE dim_actor (
    actor_key INTEGER PRIMARY KEY,
    actor_id INTEGER NOT NULL UNIQUE,
    first_name TEXT,
    last_name TEXT,
    full_name TEXT,
    last_update TEXT
);

CREATE TABLE dim_category (
    category_key INTEGER PRIMARY KEY,
    category_id INTEGER NOT NULL UNIQUE,
    category_name TEXT NOT NULL,
    last_update TEXT
);

CREATE TABLE bridge_film_actor (
    film_key INTEGER NOT NULL,
    actor_key INTEGER NOT NULL,
    film_id INTEGER NOT NULL,
    actor_id INTEGER NOT NULL,
    PRIMARY KEY (film_key, actor_key),
    FOREIGN KEY (film_key) REFERENCES dim_film(film_key),
    FOREIGN KEY (actor_key) REFERENCES dim_actor(actor_key)
);

CREATE TABLE bridge_film_category (
    film_key INTEGER NOT NULL,
    category_key INTEGER NOT NULL,
    film_id INTEGER NOT NULL,
    category_id INTEGER NOT NULL,
    PRIMARY KEY (film_key, category_key),
    FOREIGN KEY (film_key) REFERENCES dim_film(film_key),
    FOREIGN KEY (category_key) REFERENCES dim_category(category_key)
);

CREATE TABLE fact_rental (
    rental_fact_key INTEGER PRIMARY KEY,
    rental_id INTEGER NOT NULL UNIQUE,
    customer_key INTEGER,
    staff_key INTEGER,
    store_key INTEGER,
    film_key INTEGER,
    rental_date_key INTEGER,
    return_date_key INTEGER,
    inventory_id INTEGER,
    rental_date TEXT,
    return_date TEXT,
    rental_count INTEGER NOT NULL DEFAULT 1,
    actual_rental_duration_days REAL,
    expected_rental_duration_days INTEGER,
    late_days REAL,
    is_late INTEGER CHECK (is_late IN (0, 1)),
    FOREIGN KEY (customer_key) REFERENCES dim_customer(customer_key),
    FOREIGN KEY (staff_key) REFERENCES dim_staff(staff_key),
    FOREIGN KEY (store_key) REFERENCES dim_store(store_key),
    FOREIGN KEY (film_key) REFERENCES dim_film(film_key),
    FOREIGN KEY (rental_date_key) REFERENCES dim_date(date_key),
    FOREIGN KEY (return_date_key) REFERENCES dim_date(date_key)
);

CREATE TABLE fact_payment (
    payment_fact_key INTEGER PRIMARY KEY,
    payment_id INTEGER NOT NULL UNIQUE,
    rental_fact_key INTEGER,
    rental_id INTEGER,
    customer_key INTEGER,
    staff_key INTEGER,
    store_key INTEGER,
    film_key INTEGER,
    payment_date_key INTEGER,
    payment_date TEXT,
    payment_count INTEGER NOT NULL DEFAULT 1,
    payment_amount REAL NOT NULL,
    FOREIGN KEY (rental_fact_key) REFERENCES fact_rental(rental_fact_key),
    FOREIGN KEY (customer_key) REFERENCES dim_customer(customer_key),
    FOREIGN KEY (staff_key) REFERENCES dim_staff(staff_key),
    FOREIGN KEY (store_key) REFERENCES dim_store(store_key),
    FOREIGN KEY (film_key) REFERENCES dim_film(film_key),
    FOREIGN KEY (payment_date_key) REFERENCES dim_date(date_key)
);

CREATE TABLE fact_inventory_snapshot (
    inventory_snapshot_key INTEGER PRIMARY KEY,
    snapshot_date_key INTEGER NOT NULL,
    store_key INTEGER,
    film_key INTEGER,
    store_id INTEGER,
    film_id INTEGER,
    inventory_count INTEGER NOT NULL,
    FOREIGN KEY (snapshot_date_key) REFERENCES dim_date(date_key),
    FOREIGN KEY (store_key) REFERENCES dim_store(store_key),
    FOREIGN KEY (film_key) REFERENCES dim_film(film_key)
);

CREATE TABLE etl_audit_run (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_timestamp TEXT NOT NULL,
    source_path TEXT NOT NULL,
    target_path TEXT NOT NULL,
    status TEXT NOT NULL,
    source_table_count INTEGER,
    warehouse_table_count INTEGER,
    notes TEXT
);

CREATE TABLE etl_quality_checks (
    check_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_timestamp TEXT NOT NULL,
    check_name TEXT NOT NULL,
    status TEXT NOT NULL,
    failed_count INTEGER NOT NULL,
    details TEXT
);
