from flask import Flask, request, jsonify, redirect, render_template
import redis
import json


# Connect to Redis
cache = redis.Redis(host='localhost', port=6379, db=0, decode_responses=True, protocol=2)

CACHE_TTL = 3600  # Cache entries expire after 1 hour (in seconds)

from flask import Flask, request, jsonify, redirect
import hashlib
import sqlite3
import os

app = Flask(__name__)

# ============================================================
# DATABASE SETUP
# ============================================================

def get_db():
    """
    Opens a connection to the SQLite database.
    Creates the database file if it doesn't exist.
    """
    db_path = os.path.join(os.path.dirname(__file__), 'urls.db')
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    
    # Original urls table — unchanged
    conn.execute('''
        CREATE TABLE IF NOT EXISTS urls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            short_code TEXT UNIQUE NOT NULL,
            long_url TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # New clicks table — one row per click event
    conn.execute('''
        CREATE TABLE IF NOT EXISTS clicks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            short_code TEXT NOT NULL,
            clicked_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ip_address TEXT,
            user_agent TEXT,
            FOREIGN KEY (short_code) REFERENCES urls (short_code)
        )
    ''')
    
    conn.commit()
    conn.close()

# ============================================================
# HELPER FUNCTIONS
# ============================================================

def generate_short_code(long_url, attempt=0):
    """
    Generates a 6-character short code from a URL using MD5.
    The attempt parameter handles collisions — if a collision
    is detected, we add a number to the URL before hashing
    to get a different code.
    """
    # On collision attempts, modify the input slightly
    input_str = long_url + str(attempt)
    hash_object = hashlib.md5(input_str.encode())
    return hash_object.hexdigest()[:6]

def is_valid_url(url):
    """
    Basic URL validation.
    Checks that the URL starts with http:// or https://
    and is not empty.
    """
    if not url:
        return False
    if not isinstance(url, str):
        return False
    if not (url.startswith('http://') or url.startswith('https://')):
        return False
    if len(url) > 2048:  # Standard max URL length
        return False
    return True

def is_valid_custom_code(code):
    """
    Validates a user-requested custom short code.
    Must be 3-20 characters, only letters, numbers, and hyphens.
    """
    if not code or not isinstance(code, str):
        return False
    if len(code) < 3 or len(code) > 20:
        return False
    allowed = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-')
    if not all(char in allowed for char in code):
        return False
    return True

def is_rate_limited(ip_address, max_requests=10, window_seconds=60):
    """
    Checks if an IP address has exceeded the rate limit.
    Uses Redis to track request counts per IP within a time window.
    Returns True if the IP should be blocked, False if allowed.
    """
    key = f"ratelimit:{ip_address}"
    
    current_count = cache.get(key)
    
    if current_count is None:
        cache.setex(key, window_seconds, 1)
        return False
    
    current_count = int(current_count)
    
    if current_count >= max_requests:
        return True
    
    cache.incr(key)
    return False


# ============================================================
# ROUTES
# ============================================================

@app.route('/')
def home():
    return render_template('index.html')
@app.route('/shorten', methods=['POST'])
def shorten():
    ip_address = request.remote_addr
    
    if is_rate_limited(ip_address):
        return jsonify({
            'error': 'Rate limit exceeded. Maximum 10 requests per minute.'
        }), 429

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Invalid JSON body'}), 400

    # !!! FIX: Extract and validate long_url here !!!
    long_url = data.get('long_url', '').strip()
    if not is_valid_url(long_url):
        return jsonify({'error': 'Invalid long_url provided'}), 400

    # Check if a custom short code was requested
    custom_code = data.get('custom_code')

    conn = get_db()

    if custom_code:
        # Validate custom code format
        if not is_valid_custom_code(custom_code):
            conn.close()
            return jsonify({
                'error': 'Custom code must be 3-20 characters, letters/numbers/hyphens only'
            }), 400

        # Check if custom code is already taken
        existing_custom = conn.execute(
            'SELECT long_url FROM urls WHERE short_code = ?',
            (custom_code,)
        ).fetchone()

        if existing_custom:
            conn.close()
            return jsonify({
                'error': f'Custom code "{custom_code}" is already taken'
            }), 409  # 409 Conflict

        # Custom code is free — use it
        short_code = custom_code

        conn.execute(
            'INSERT INTO urls (short_code, long_url) VALUES (?, ?)',
            (short_code, long_url)
        )
        conn.commit()
        conn.close()

        cache.setex(short_code, CACHE_TTL, long_url)

        return jsonify({
            'short_url': f'http://localhost:5000/{short_code}',
            'short_code': short_code,
            'status': 'created',
            'type': 'custom'
        }), 201

    # No custom code requested — fall through to existing auto-generation logic
    existing = conn.execute(
        'SELECT short_code FROM urls WHERE long_url = ?',
        (long_url,)
    ).fetchone()

    if existing:
        short_code = existing['short_code']
        conn.close()
        cache.setex(short_code, CACHE_TTL, long_url)
        return jsonify({
            'short_url': f'http://localhost:5000/{short_code}',
            'short_code': short_code,
            'status': 'already_exists'
        }), 200

    attempt = 0
    while True:
        short_code = generate_short_code(long_url, attempt)
        collision = conn.execute(
            'SELECT long_url FROM urls WHERE short_code = ?',
            (short_code,)
        ).fetchone()
        if not collision:
            break
        attempt += 1

    conn.execute(
        'INSERT INTO urls (short_code, long_url) VALUES (?, ?)',
        (short_code, long_url)
    )
    conn.commit()
    conn.close()

    cache.setex(short_code, CACHE_TTL, long_url)

    return jsonify({
        'short_url': f'http://localhost:5000/{short_code}',
        'short_code': short_code,
        'status': 'created',
        'type': 'auto'
    }), 201
@app.route('/<short_code>', methods=['GET'])
def redirect_url(short_code):
    if len(short_code) < 3 or len(short_code) > 20:
        return jsonify({'error': 'Invalid short code format'}), 400
    
    allowed = set('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-')
    if not all(char in allowed for char in short_code):
        return jsonify({'error': 'Invalid short code format'}), 400

    # ... rest of your function stays exactly the same

    # Step 1 — Check Redis cache first
    long_url = cache.get(short_code)

    if long_url:
        # Cache HIT — serve from memory, record click, return immediately
        ip_address = request.remote_addr
        user_agent = request.headers.get('User-Agent', 'unknown')
        conn = get_db()
        conn.execute(
            'INSERT INTO clicks (short_code, ip_address, user_agent) VALUES (?, ?, ?)',
            (short_code, ip_address, user_agent)
        )
        conn.commit()
        conn.close()
        return redirect(long_url, code=302)

    # Step 2 — Cache MISS — go to database
    conn = get_db()
    result = conn.execute(
        'SELECT long_url FROM urls WHERE short_code = ?',
        (short_code,)
    ).fetchone()

    if not result:
        conn.close()
        return jsonify({'error': 'Short URL not found'}), 404

    long_url = result['long_url']

    # Record click
    ip_address = request.remote_addr
    user_agent = request.headers.get('User-Agent', 'unknown')
    conn.execute(
        'INSERT INTO clicks (short_code, ip_address, user_agent) VALUES (?, ?, ?)',
        (short_code, ip_address, user_agent)
    )
    conn.commit()
    conn.close()

    # Store in cache for next time
    # Store in cache for next time
    
    cache.setex(short_code, CACHE_TTL, long_url)
    

    return redirect(long_url, code=302)
@app.route('/analytics/<short_code>', methods=['GET'])
def analytics(short_code):
    conn = get_db()

    url_result = conn.execute(
        'SELECT long_url, created_at FROM urls WHERE short_code = ?',
        (short_code,)
    ).fetchone()

    if not url_result:
        conn.close()
        return jsonify({'error': 'Short URL not found'}), 404

    total_clicks = conn.execute(
        'SELECT COUNT(*) as count FROM clicks WHERE short_code = ?',
        (short_code,)
    ).fetchone()['count']

    last_click = conn.execute(
        'SELECT clicked_at FROM clicks WHERE short_code = ? ORDER BY clicked_at DESC LIMIT 1',
        (short_code,)
    ).fetchone()

    unique_visitors = conn.execute(
        'SELECT COUNT(DISTINCT ip_address) as count FROM clicks WHERE short_code = ?',
        (short_code,)
    ).fetchone()['count']

    recent_clicks = conn.execute(
        'SELECT clicked_at, ip_address FROM clicks WHERE short_code = ? ORDER BY clicked_at DESC LIMIT 10',
        (short_code,)
    ).fetchall()

    conn.close()

    # Check if currently in cache
    cached = cache.get(short_code) is not None
    ttl = cache.ttl(short_code)  # Seconds until cache expires

    return jsonify({
        'short_code': short_code,
        'long_url': url_result['long_url'],
        'created_at': url_result['created_at'],
        'total_clicks': total_clicks,
        'unique_visitors': unique_visitors,
        'last_clicked': last_click['clicked_at'] if last_click else None,
        'cache_status': 'HIT' if cached else 'MISS',
        'cache_ttl_seconds': ttl if ttl > 0 else None,
        'recent_clicks': [
            {
                'clicked_at': click['clicked_at'],
                'ip_address': click['ip_address']
            }
            for click in recent_clicks
        ]
    })
if __name__ == '__main__':
    # Initialize the database tables if they don't exist
    init_db()
    
    # Start the Flask development server
    print("Starting URL shortener server on http://127.0.0.1:5000")
    app.run(debug=True, port=5000)