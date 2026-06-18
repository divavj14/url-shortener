# URL Shortener

A full-stack URL shortening service built from scratch with Flask, SQLite, and Redis — featuring custom short codes, click analytics, and rate limiting.

## Features

- Shorten any URL into a compact, shareable link
- Choose a custom short code instead of a random one
- Click analytics — total clicks, unique visitors, click history
- Redis caching for fast redirects on frequently visited links
- Rate limiting to prevent API abuse
- Simple web interface — no technical knowledge needed to use it

## Tech Stack

- **Backend:** Python, Flask
- **Database:** SQLite
- **Caching:** Redis (Memurai on Windows for local development)
- **Frontend:** HTML, CSS, vanilla JavaScript

## How It Works

1. A user submits a long URL through the web form or API
2. The backend generates a 6-character short code using MD5 hashing, or accepts a custom code if provided
3. The mapping is stored in SQLite and immediately cached in Redis
4. When someone visits the short URL, the backend checks Redis first (cache hit) before falling back to the database (cache miss), then redirects the user and logs the click

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/shorten` | Shorten a URL. Body: `{"long_url": "...", "custom_code": "optional"}` |
| GET | `/<short_code>` | Redirects to the original URL |
| GET | `/analytics/<short_code>` | Returns click statistics for a short URL |

## Running Locally

1. Clone this repository
2. Install dependencies: `pip install flask redis`
3. Install and run Redis (or Memurai on Windows) on port 6379
4. Run the app: `python app.py`
5. Open `http://localhost:5000` in your browser

## What I Learned

- REST API design and proper HTTP status code usage (200, 201, 400, 404, 409, 429)
- SQL database design with primary keys, foreign keys, and parameterised queries to prevent SQL injection
- Caching strategies — cache hit/miss patterns, TTL, and the cache-aside pattern
- Rate limiting using atomic Redis operations (fixed window algorithm)
- Debugging real production-style issues including a Redis protocol version mismatch (RESP2 vs RESP3) and whitespace handling in user input validation

## Known Limitations

- IP-based rate limiting can affect multiple users sharing one network
- SQLite is used for simplicity; production would use PostgreSQL for better concurrent write handling
- No authentication system — all URLs are public