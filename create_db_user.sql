-- Run this from Terminal:
--   psql -U andrew postgres -f create_db_user.sql

-- 1. Create the database (will error if it already exists, that's OK)
CREATE DATABASE space_game;

-- 2. Connect and enable PostGIS
\c space_game
CREATE EXTENSION IF NOT EXISTS postgis;
