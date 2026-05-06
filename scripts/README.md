Standalone debug helpers for backend development.

`debug_db_connection.py` probes the same Postgres/Supabase connection settings used by the API and reports:

- parsed host, port, database, and user
- whether the URL looks like a pooled or direct Supabase endpoint
- DNS resolution
- raw TCP reachability
- an actual `asyncpg` login using `ssl="require"`

Run it from `backend/`:

```bash
source env/bin/activate
python scripts/debug_db_connection.py
python scripts/debug_db_connection.py --target pooled
python scripts/debug_db_connection.py --target direct --timeout 15
```
