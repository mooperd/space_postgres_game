"""Space Postgres Game – Schema bootstrap & Python API."""

import psycopg2
import psycopg2.extras
from contextlib import contextmanager
from typing import Optional

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS postgis;

-- 1. PHYSICS ENGINE (Source of Truth - Millimeters)
CREATE TABLE IF NOT EXISTS local_objects (
    object_id       BIGINT PRIMARY KEY,
    object_name     TEXT NOT NULL,
    object_type     TEXT CHECK (object_type IN ('SHIP', 'ASTEROID', 'STATION', 'MISSILE')),

    pos_x           BIGINT NOT NULL DEFAULT 0,
    pos_y           BIGINT NOT NULL DEFAULT 0,
    pos_z           BIGINT NOT NULL DEFAULT 0,

    vel_x           BIGINT NOT NULL DEFAULT 0,
    vel_y           BIGINT NOT NULL DEFAULT 0,
    vel_z           BIGINT NOT NULL DEFAULT 0,

    acc_x           BIGINT NOT NULL DEFAULT 0,
    acc_y           BIGINT NOT NULL DEFAULT 0,
    acc_z           BIGINT NOT NULL DEFAULT 0,

    -- MASS: mantissa × 10^exponent  (kg)
    mass_man        BIGINT NOT NULL DEFAULT 1000,
    mass_exp        INT NOT NULL DEFAULT 0,

    -- Precomputed float for gravity loops (kg)
    mass_real FLOAT GENERATED ALWAYS AS (
        mass_man * power(10.0, mass_exp)
    ) STORED,

    density_g_m3    BIGINT NOT NULL DEFAULT 1000000,
    object_temp     INT NOT NULL DEFAULT 293,

    -- DERIVED RADIUS (Meters) — uses mass_real (kg)
    radius_m FLOAT GENERATED ALWAYS AS (
        power((3.0 * (mass_man * power(10.0, mass_exp) * 1000.0 / NULLIF(density_g_m3, 0))) / (4.0 * PI()), 1.0/3.0)
    ) STORED,

    -- SPATIAL SEARCH LAYER (Meters)
    geom GEOMETRY(PointZ, 0) GENERATED ALWAYS AS (
        ST_MakePoint(pos_x / 1000.0, pos_y / 1000.0, pos_z / 1000.0)
    ) STORED
);

-- 2. GLOBAL REGISTRY (1-Meter Grid)
CREATE TABLE IF NOT EXISTS global_objects (
    object_id       BIGINT PRIMARY KEY REFERENCES local_objects(object_id) ON DELETE CASCADE,
    grid_x          BIGINT NOT NULL,
    grid_y          BIGINT NOT NULL,
    grid_z          BIGINT NOT NULL,
    last_tick       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. INDEXES
CREATE INDEX IF NOT EXISTS idx_local_geom_3d ON local_objects USING GIST (geom);
CREATE INDEX IF NOT EXISTS idx_global_grid ON global_objects (grid_x, grid_y, grid_z);

-- 4. TICK FUNCTION
CREATE OR REPLACE FUNCTION proc_tick_object(target_id BIGINT, delta_t_sec INT)
RETURNS VOID AS $$
BEGIN
    UPDATE local_objects
    SET
        vel_x = vel_x + (acc_x * delta_t_sec),
        vel_y = vel_y + (acc_y * delta_t_sec),
        vel_z = vel_z + (acc_z * delta_t_sec),
        pos_x = pos_x + (vel_x * delta_t_sec),
        pos_y = pos_y + (vel_y * delta_t_sec),
        pos_z = pos_z + (vel_z * delta_t_sec)
    WHERE object_id = target_id;

    INSERT INTO global_objects (object_id, grid_x, grid_y, grid_z, last_tick)
    SELECT object_id, pos_x/1000, pos_y/1000, pos_z/1000, CURRENT_TIMESTAMP
    FROM local_objects WHERE object_id = target_id
    ON CONFLICT (object_id) DO UPDATE SET
        grid_x = EXCLUDED.grid_x,
        grid_y = EXCLUDED.grid_y,
        grid_z = EXCLUDED.grid_z,
        last_tick = EXCLUDED.last_tick;
END;
$$ LANGUAGE plpgsql;
"""


class SpaceDB:
    """API for the PostgreSQL + PostGIS solar system engine."""

    def __init__(self, dsn: str = "dbname=space_game"):
        """Connect to Postgres. *dsn* is any libpq connection string."""
        self._dsn = dsn
        self._conn = psycopg2.connect(dsn)
        self._conn.autocommit = True

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self):
        self._conn.close()

    @staticmethod
    def ensure_database(dsn: str = "dbname=space_game"):
        """Create the space_game database if it doesn't exist."""
        import re
        m = re.search(r'dbname=(\S+)', dsn)
        target_db = m.group(1) if m else "space_game"
        if m:
            bootstrap_dsn = dsn.replace(f"dbname={target_db}", "dbname=postgres")
        else:
            bootstrap_dsn = dsn + " dbname=postgres" if dsn.strip() else "dbname=postgres"
        conn = psycopg2.connect(bootstrap_dsn)
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM pg_database WHERE datname = %s;", (target_db,))
        if not cur.fetchone():
            cur.execute(f'CREATE DATABASE "{target_db}";')
            print(f"Database '{target_db}' created.")
        else:
            print(f"Database '{target_db}' already exists.")
        cur.close()
        conn.close()

    @contextmanager
    def _cursor(self):
        cur = self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            yield cur
        finally:
            cur.close()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def create_schema(self):
        """Create all tables, indexes and functions (idempotent)."""
        with self._cursor() as cur:
            cur.execute(SCHEMA_SQL)

    def drop_schema(self):
        """Drop all game tables (destructive!)."""
        with self._cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS global_objects CASCADE;")
            cur.execute("DROP TABLE IF EXISTS local_objects CASCADE;")
            cur.execute("DROP FUNCTION IF EXISTS proc_tick_object;")

    # ------------------------------------------------------------------
    # Object CRUD
    # ------------------------------------------------------------------

    def create_object(
        self,
        object_id: int,
        name: str,
        object_type: str = "SHIP",
        pos: tuple[int, int, int] = (0, 0, 0),
        vel: tuple[int, int, int] = (0, 0, 0),
        acc: tuple[int, int, int] = (0, 0, 0),
        mass_man: int = 1000,
        mass_exp: int = 0,
        density_g_m3: int = 1_000_000,
        object_temp: int = 293,
    ) -> dict:
        """Insert a new object and return its row."""
        sql = """
            INSERT INTO local_objects
                (object_id, object_name, object_type,
                 pos_x, pos_y, pos_z,
                 vel_x, vel_y, vel_z,
                 acc_x, acc_y, acc_z,
                 mass_man, mass_exp, density_g_m3, object_temp)
            VALUES (%s,%s,%s, %s,%s,%s, %s,%s,%s, %s,%s,%s, %s,%s,%s,%s)
            RETURNING *;
        """
        with self._cursor() as cur:
            cur.execute(sql, (
                object_id, name, object_type,
                *pos, *vel, *acc,
                mass_man, mass_exp, density_g_m3, object_temp,
            ))
            row = cur.fetchone()
        self._sync_global(object_id)
        return dict(row)

    def get_object(self, object_id: int) -> Optional[dict]:
        """Return a single object or None."""
        with self._cursor() as cur:
            cur.execute("SELECT * FROM local_objects WHERE object_id = %s;", (object_id,))
            row = cur.fetchone()
        return dict(row) if row else None

    def list_objects(self, object_type: Optional[str] = None) -> list[dict]:
        """List objects, optionally filtered by type."""
        if object_type:
            sql = "SELECT * FROM local_objects WHERE object_type = %s ORDER BY object_id;"
            params: tuple = (object_type,)
        else:
            sql = "SELECT * FROM local_objects ORDER BY object_id;"
            params = ()
        with self._cursor() as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]

    def delete_object(self, object_id: int) -> bool:
        """Delete an object. Returns True if it existed."""
        with self._cursor() as cur:
            cur.execute("DELETE FROM local_objects WHERE object_id = %s;", (object_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Controls
    # ------------------------------------------------------------------

    def set_acceleration(self, object_id: int, acc: tuple[int, int, int]):
        """Set the acceleration vector (mm/s²) for an object."""
        with self._cursor() as cur:
            cur.execute(
                "UPDATE local_objects SET acc_x=%s, acc_y=%s, acc_z=%s WHERE object_id=%s;",
                (*acc, object_id),
            )

    def set_velocity(self, object_id: int, vel: tuple[int, int, int]):
        """Set the velocity vector (mm/s) directly."""
        with self._cursor() as cur:
            cur.execute(
                "UPDATE local_objects SET vel_x=%s, vel_y=%s, vel_z=%s WHERE object_id=%s;",
                (*vel, object_id),
            )

    def set_position(self, object_id: int, pos: tuple[int, int, int]):
        """Teleport an object (mm)."""
        with self._cursor() as cur:
            cur.execute(
                "UPDATE local_objects SET pos_x=%s, pos_y=%s, pos_z=%s WHERE object_id=%s;",
                (*pos, object_id),
            )
        self._sync_global(object_id)

    def set_temperature(self, object_id: int, temp_k: int):
        """Set thermal signature in Kelvin."""
        with self._cursor() as cur:
            cur.execute(
                "UPDATE local_objects SET object_temp=%s WHERE object_id=%s;",
                (temp_k, object_id),
            )

    # ------------------------------------------------------------------
    # Physics Tick
    # ------------------------------------------------------------------

    def tick(self, object_id: int, delta_t_sec: int = 1):
        """Advance one object by *delta_t_sec* seconds."""
        with self._cursor() as cur:
            cur.execute("SELECT proc_tick_object(%s, %s);", (object_id, delta_t_sec))

    def tick_all(self, delta_t_sec: int = 1):
        """Advance every object by *delta_t_sec* seconds."""
        with self._cursor() as cur:
            cur.execute("SELECT object_id FROM local_objects ORDER BY object_id;")
            ids = [r["object_id"] for r in cur.fetchall()]
        for oid in ids:
            self.tick(oid, delta_t_sec)

    # ------------------------------------------------------------------
    # Spatial Queries (distances in metres)
    # ------------------------------------------------------------------

    def find_nearby(self, object_id: int, range_m: float) -> list[dict]:
        """Return all objects within *range_m* metres of the given object."""
        sql = """
            SELECT b.*
            FROM local_objects a, local_objects b
            WHERE a.object_id = %s
              AND b.object_id != a.object_id
              AND ST_3DDWithin(a.geom, b.geom, %s)
            ORDER BY ST_3DDistance(a.geom, b.geom);
        """
        with self._cursor() as cur:
            cur.execute(sql, (object_id, range_m))
            return [dict(r) for r in cur.fetchall()]

    def find_nearby_point(self, pos_mm: tuple[int, int, int], range_m: float) -> list[dict]:
        """Return all objects within *range_m* metres of an arbitrary point (mm)."""
        px, py, pz = pos_mm[0] / 1000.0, pos_mm[1] / 1000.0, pos_mm[2] / 1000.0
        sql = """
            SELECT *
            FROM local_objects
            WHERE ST_3DDWithin(
                geom,
                ST_MakePoint(%s, %s, %s)::geometry(PointZ, 0),
                %s
            )
            ORDER BY ST_3DDistance(geom, ST_MakePoint(%s, %s, %s)::geometry(PointZ, 0));
        """
        with self._cursor() as cur:
            cur.execute(sql, (px, py, pz, range_m, px, py, pz))
            return [dict(r) for r in cur.fetchall()]

    def find_hot_objects(self, min_temp_k: int = 500) -> list[dict]:
        """IR sensor sweep – find objects above a thermal threshold."""
        with self._cursor() as cur:
            cur.execute(
                "SELECT * FROM local_objects WHERE object_temp >= %s ORDER BY object_temp DESC;",
                (min_temp_k,),
            )
            return [dict(r) for r in cur.fetchall()]

    def distance_between(self, id_a: int, id_b: int) -> Optional[float]:
        """Return the 3-D distance in metres between two objects, or None."""
        sql = """
            SELECT ST_3DDistance(a.geom, b.geom) AS dist_m
            FROM local_objects a, local_objects b
            WHERE a.object_id = %s AND b.object_id = %s;
        """
        with self._cursor() as cur:
            cur.execute(sql, (id_a, id_b))
            row = cur.fetchone()
        return row["dist_m"] if row else None

    def get_grid_position(self, object_id: int) -> Optional[dict]:
        """Return the 1-metre grid snapshot for an object."""
        with self._cursor() as cur:
            cur.execute("SELECT * FROM global_objects WHERE object_id = %s;", (object_id,))
            row = cur.fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _sync_global(self, object_id: int):
        sql = """
            INSERT INTO global_objects (object_id, grid_x, grid_y, grid_z, last_tick)
            SELECT object_id, pos_x/1000, pos_y/1000, pos_z/1000, CURRENT_TIMESTAMP
            FROM local_objects WHERE object_id = %s
            ON CONFLICT (object_id) DO UPDATE SET
                grid_x = EXCLUDED.grid_x,
                grid_y = EXCLUDED.grid_y,
                grid_z = EXCLUDED.grid_z,
                last_tick = EXCLUDED.last_tick;
        """
        with self._cursor() as cur:
            cur.execute(sql, (object_id,))


# ----------------------------------------------------------------------
# CLI demo
# ----------------------------------------------------------------------

def main():
    import argparse, json

    parser = argparse.ArgumentParser(description="Space Postgres Game")
    parser.add_argument("--dsn", default="dbname=space_game", help="libpq connection string")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("init", help="Create schema")
    sub.add_parser("reset", help="Drop & recreate schema")

    p_add = sub.add_parser("add", help="Create an object")
    p_add.add_argument("id", type=int)
    p_add.add_argument("name")
    p_add.add_argument("--type", default="SHIP", choices=["SHIP", "ASTEROID", "STATION", "MISSILE"])
    p_add.add_argument("--pos", type=int, nargs=3, default=[0, 0, 0], metavar=("X", "Y", "Z"))
    p_add.add_argument("--vel", type=int, nargs=3, default=[0, 0, 0], metavar=("X", "Y", "Z"))
    p_add.add_argument("--mass-man", type=int, default=1000, help="Mass mantissa (kg)")
    p_add.add_argument("--mass-exp", type=int, default=0, help="Mass exponent (10^n)")

    p_get = sub.add_parser("get", help="Get an object")
    p_get.add_argument("id", type=int)

    p_ls = sub.add_parser("list", help="List objects")
    p_ls.add_argument("--type", default=None)

    p_del = sub.add_parser("delete", help="Delete an object")
    p_del.add_argument("id", type=int)

    p_acc = sub.add_parser("accel", help="Set acceleration (mm/s²)")
    p_acc.add_argument("id", type=int)
    p_acc.add_argument("ax", type=int)
    p_acc.add_argument("ay", type=int)
    p_acc.add_argument("az", type=int)

    p_tick = sub.add_parser("tick", help="Advance simulation")
    p_tick.add_argument("--id", type=int, default=None, help="Single object (omit for all)")
    p_tick.add_argument("--dt", type=int, default=1, help="Delta-t in seconds")

    p_near = sub.add_parser("nearby", help="Find objects near another")
    p_near.add_argument("id", type=int)
    p_near.add_argument("range_m", type=float)

    p_dist = sub.add_parser("distance", help="Distance between two objects (m)")
    p_dist.add_argument("a", type=int)
    p_dist.add_argument("b", type=int)

    p_ir = sub.add_parser("ir", help="IR sensor sweep")
    p_ir.add_argument("--min-temp", type=int, default=500)

    args = parser.parse_args()

    if args.cmd in ("init", "reset", None):
        SpaceDB.ensure_database(args.dsn)

    db = SpaceDB(dsn=args.dsn)

    def dump(obj):
        print(json.dumps(obj, indent=2, default=str))

    try:
        if args.cmd == "init":
            db.create_schema()
            print("Schema created.")
        elif args.cmd == "reset":
            db.drop_schema()
            db.create_schema()
            print("Schema reset.")
        elif args.cmd == "add":
            row = db.create_object(args.id, args.name, args.type,
                                   tuple(args.pos), tuple(args.vel),
                                   mass_man=args.mass_man, mass_exp=args.mass_exp)
            dump(row)
        elif args.cmd == "get":
            dump(db.get_object(args.id))
        elif args.cmd == "list":
            dump(db.list_objects(args.type))
        elif args.cmd == "delete":
            ok = db.delete_object(args.id)
            print("Deleted." if ok else "Not found.")
        elif args.cmd == "accel":
            db.set_acceleration(args.id, (args.ax, args.ay, args.az))
            print("Acceleration set.")
        elif args.cmd == "tick":
            if args.id is not None:
                db.tick(args.id, args.dt)
                print(f"Ticked object {args.id} by {args.dt}s.")
            else:
                db.tick_all(args.dt)
                print(f"Ticked all objects by {args.dt}s.")
        elif args.cmd == "nearby":
            dump(db.find_nearby(args.id, args.range_m))
        elif args.cmd == "distance":
            d = db.distance_between(args.a, args.b)
            print(f"{d:.3f} metres" if d is not None else "Not found.")
        elif args.cmd == "ir":
            dump(db.find_hot_objects(args.min_temp))
        else:
            parser.print_help()
    finally:
        db.close()


if __name__ == "__main__":
    main()
