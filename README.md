# 🚀 Space Postgres Game

A simultaneous-action space simulation where **PostgreSQL is the physics engine** and **PostGIS** handles spatial queries. Players command ships in a real-scale solar system — all state, physics, and queries live in the database.

---

## Concept

All players submit commands (thrust vectors, temperature changes, teleports) concurrently. When everyone is ready, a single **tick** advances the entire universe at once. This is a **simultaneous-resolution** model (like Diplomacy or Frozen Synapse) — not turn-based, not real-time.

The simulation runs at the scale of the real solar system. Positions are stored in **millimeters** as integers for precision. Distances between planets are accurate. Orbital velocities are accurate. You are commanding spacecraft across actual interplanetary distances.

---

## Architecture

| Component | Role |
|---|---|
| **`space.py`** | Python class wrapping all SQL: schema management, CRUD, physics tick, spatial queries |
| **`api.py`** | Flask REST API exposing everything over HTTP |
| **`templates/index.html`** | Dark-themed Bootstrap dashboard for creating objects, issuing commands, ticking, and querying |
| **`seed_solar_system.py`** | Seeds ~60 real solar system bodies (Sun, 8 planets, dwarf planets, 30+ moons, asteroids, comets) with accurate physical data |

---

## How It Works

### Objects

Everything in the simulation is a row in the `local_objects` table. Each object has:

- **Identity:** ID, name, type (`SHIP`, `ASTEROID`, `STATION`, `MISSILE`)
- **Position:** `pos_x`, `pos_y`, `pos_z` — in millimeters (BIGINT)
- **Velocity:** `vel_x`, `vel_y`, `vel_z` — in mm/s (BIGINT)
- **Acceleration:** `acc_x`, `acc_y`, `acc_z` — in mm/s² (BIGINT)
- **Physical properties:** mass (mantissa × 10^exponent kg), density (g/m³), temperature (K)
- **Derived columns:** `radius_m` (computed from mass and density), `mass_real` (float for gravity), `geom` (PostGIS 3D point in metres for spatial indexing)

### Commands

Players control objects by setting:

| Command | What it does |
|---|---|
| **Set Acceleration** | Applies a constant thrust vector (mm/s²) |
| **Set Velocity** | Directly sets velocity (mm/s) — useful for course corrections |
| **Teleport** | Moves an object instantly to new coordinates (mm) |
| **Set Temperature** | Changes thermal signature (K) — affects IR detectability |

All commands are submitted before the tick. They take effect when the universe advances.

### The Tick

When the tick runs, the database executes a stored procedure (`proc_tick_object`) for every object:

1. **Velocity update:** `vel += acc × dt`
2. **Position update:** `pos += vel × dt`
3. **Grid sync:** The object's 1-metre grid position is written to `global_objects`

This is basic Euler integration. The upcoming orbital mechanics package (see below) replaces this with Velocity Verlet for much better accuracy.

All objects advance simultaneously in a single transaction. If anything fails, the entire tick rolls back — no partial universe state.

### Spatial Queries (PostGIS)

The `geom` column is a PostGIS `PointZ` geometry, auto-computed from position and indexed with a 3D GiST index. This enables fast spatial queries:

| Query | What it does |
|---|---|
| **Find Nearby** | All objects within N metres of a given object |
| **Point Search** | All objects within N metres of an arbitrary coordinate |
| **Distance** | Exact 3D distance between two objects (metres) |
| **IR Sweep** | All objects above a thermal threshold — simulates infrared sensors |

These queries scale efficiently even with thousands of objects thanks to the spatial index.

---

## The Solar System

`seed_solar_system.py` populates the database with real data:

- **The Sun** at the origin
- **8 planets** at their mean orbital distances, with correct orbital velocities
- **5 dwarf planets** (Pluto, Ceres, Eris, Haumea, Makemake, Sedna)
- **30+ moons** (Moon, Phobos, Deimos, Galilean moons, Titan, Enceladus, Triton, Charon, and more)
- **13 named asteroids** (Vesta, Pallas, Eros, Bennu, Ryugu, etc.)
- **Notable comets and TNOs** (Halley's Comet, 67P, Quaoar, etc.)

All positions are along the +X axis at mean orbital radius. All velocities are along +Y at mean orbital speed. Masses use mantissa × 10^exponent notation to handle the range from 35 kg (Itokawa) to 1.989 × 10³⁰ kg (Sun) without floating-point loss.

---

## Getting Started

### Prerequisites

- PostgreSQL with PostGIS extension
- Python 3.10+
- `psycopg2` and `flask`

### Setup

```bash
pip install psycopg2-binary flask

# Start the server (auto-creates the database and schema)
python api.py

# In another terminal, seed the solar system
python seed_solar_system.py
```

The dashboard is at **http://127.0.0.1:5009**.

### Environment

Set `SPACE_DSN` to override the default connection string:

```bash
export SPACE_DSN="dbname=space_game host=localhost user=postgres password=secret"
```

### CLI

`space.py` also has a CLI for scripting:

```bash
python space.py init                          # Create schema
python space.py add 9999 "My Ship" --type SHIP --pos 149597870700000 0 0
python space.py accel 9999 1000 0 0           # Thrust at 1 m/s²
python space.py tick --dt 3600                # Advance 1 hour
python space.py nearby 9999 1000000           # What's within 1000 km?
python space.py distance 9999 4               # How far from Earth?
```

---

## Units Reference

| Quantity | Unit | Storage |
|---|---|---|
| Position | millimeters | `BIGINT` |
| Velocity | mm/s | `BIGINT` |
| Acceleration | mm/s² | `BIGINT` |
| Mass | kg (mantissa × 10^exp) | `BIGINT` + `INT` |
| Density | g/m³ | `BIGINT` |
| Temperature | Kelvin | `INT` |
| Spatial index | metres | `FLOAT` (PostGIS geometry) |
| Radius | metres | `FLOAT` (derived) |
| Tick duration | seconds | `INT` |

**Why millimeters?** Integer arithmetic avoids floating-point drift over long simulations. Millimeter precision is more than sufficient for spacecraft — GPS is accurate to ~10mm.

---

## Roadmap: Orbital Mechanics Package

The current Euler integrator is a placeholder. The [Orbital Mechanics Package Specification](Orbital_Mechanics_Package_Specification.md) defines the next phase:

- **Kepler rails** — Planets and moons follow analytically-computed elliptical orbits instead of numerical integration
- **CR3BP gravity** — Ships experience gravity from two bodies (parent + grandparent), enabling Lagrange points and realistic slingshots
- **Velocity Verlet integration** — Energy-conserving integrator replaces Euler
- **Adaptive sub-stepping** — Small time steps near planets, large steps in deep space
- **SOI transitions** — Ships automatically transfer between gravitational spheres of influence
- **Trajectory preview** — Simulate a maneuver without committing, for planning burns
- **Energy conservation diagnostics** — Automatic accuracy verification

All implemented as PostgreSQL stored procedures. The database remains the physics engine.

---

## License

See repository for license details.
