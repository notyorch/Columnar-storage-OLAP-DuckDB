DROP TABLE IF EXISTS past_rates;
DROP TABLE IF EXISTS listings;

CREATE TABLE listings (
    listing_id BIGINT PRIMARY KEY,
    country TEXT,
    city TEXT,
    room_type TEXT,
    superhost BOOLEAN,
    accommodates INTEGER,
    bedrooms NUMERIC,
    bathrooms NUMERIC,
    beds NUMERIC,
    minimum_nights INTEGER,
    maximum_nights INTEGER,
    price NUMERIC
);

CREATE TABLE past_rates (
    listing_id BIGINT NOT NULL,
    date DATE NOT NULL,
    country TEXT,
    city TEXT,
    occupancy DOUBLE PRECISION,
    rate_avg DOUBLE PRECISION,
    booked_rate_avg DOUBLE PRECISION,
    revenue DOUBLE PRECISION,
    length_of_stay_avg DOUBLE PRECISION,
    booking_lead_time_avg DOUBLE PRECISION,
    PRIMARY KEY (listing_id, date)
);

CREATE INDEX IF NOT EXISTS idx_past_rates_date ON past_rates (date);
CREATE INDEX IF NOT EXISTS idx_past_rates_country_city ON past_rates (country, city);
CREATE INDEX IF NOT EXISTS idx_past_rates_listing ON past_rates (listing_id);
