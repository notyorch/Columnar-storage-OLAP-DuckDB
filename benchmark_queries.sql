-- ============================================================================
-- Benchmark Queries
-- ============================================================================

-- 1. Narrow aggregation
-- Which countries generate the most total revenue, and what's their average occupancy rate?
SELECT
    country,
    SUM(revenue)    AS total_revenue,
    AVG(occupancy)  AS avg_occupancy,
    COUNT(*)        AS months
FROM past_rates
GROUP BY country
ORDER BY total_revenue DESC;

-- 2. Wide aggregation
-- What are the top 20 cities by revenue, and how do their rates, occupancy,
-- booking lead times, and listing counts compare?
SELECT
    country,
    city,
    AVG(occupancy)              AS avg_occupancy,
    AVG(rate_avg)               AS avg_rate,
    AVG(booked_rate_avg)        AS avg_booked_rate,
    SUM(revenue)                AS total_revenue,
    AVG(length_of_stay_avg)     AS avg_los,
    AVG(booking_lead_time_avg)  AS avg_lead_time,
    COUNT(DISTINCT listing_id)  AS active_listings
FROM past_rates
GROUP BY country, city
ORDER BY total_revenue DESC
LIMIT 20;

-- 3. Point lookup
-- What are all the details for a specific listing (ID 11204254)?
SELECT *
FROM listings
WHERE listing_id = 11204254;

-- 4. Date-range filter + aggregation
-- What was the daily total revenue and average occupancy during the
-- June-August 2025 summer season?
SELECT
    date,
    SUM(revenue)   AS total_revenue,
    AVG(occupancy) AS avg_occupancy
FROM past_rates
WHERE date BETWEEN '2025-06-01' AND '2025-08-01'
GROUP BY date
ORDER BY date;

-- 5. JOIN + aggregation
-- How does performance (occupancy, nightly rate, total revenue) differ
-- across room types and superhost status?
SELECT
    l.room_type,
    l.superhost,
    AVG(pr.occupancy)   AS avg_occupancy,
    AVG(pr.rate_avg)    AS avg_rate,
    SUM(pr.revenue)     AS total_revenue,
    COUNT(*)            AS observations
FROM past_rates  pr
JOIN listings    l  USING (listing_id)
GROUP BY l.room_type, l.superhost
ORDER BY total_revenue DESC;
