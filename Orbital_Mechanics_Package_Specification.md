# Orbital Mechanics Package — Specification

A set of PostgreSQL functions and supporting schema changes that implement CR3BP gravity with Kepler rails and adaptive Velocity Verlet integration, all in pure SQL.

---

## Table of Contents

1. [Schema Changes](#part-1-schema-changes-to-local_objects)
2. [kepler_position()](#part-2-sql-function--kepler_positionbody_id-time_ms)
3. [compute_substep_dt()](#part-3-sql-function--compute_substep_dttotal_seconds)
4. [eval_kepler_cache()](#part-4-sql-function--eval_kepler_cachetime_ms)
5. [interpolate_kepler_cache()](#part-5-sql-function--interpolate_kepler_cachet_start_ms-t_end_ms-fraction)
6. [compute_gravity_cr3bp()](#part-6-sql-function--compute_gravity_cr3bp)
7. [verlet_position_step()](#part-7-sql-function--verlet_position_stepdt_sec)
8. [verlet_velocity_step()](#part-8-sql-function--verlet_velocity_stepdt_sec)
9. [check_soi_transitions()](#part-9-sql-function--check_soi_transitions)
10. [proc_tick_universe()](#part-10-sql-function--proc_tick_universetotal_seconds_int)
11. [preview_trajectory()](#part-11-sql-function--preview_trajectoryobject_id-total_seconds-num_points)
12. [Energy Conservation Diagnostic](#part-12-energy-conservation-diagnostic)
13. [Seed Data Changes](#seed-data-changes)
14. [Implementation Order](#dependency-order-for-implementation)
15. [Player Experience](#what-the-player-experiences)

---

## Part 1: Schema Changes to `local_objects`

### New Columns

| Column | Type | Default | Why |
|---|---|---|---|
| `orbit_mode` | `TEXT CHECK ('KEPLER', 'ACTIVE')` | `'ACTIVE'` | Determines whether the object is on a rail or being integrated. Planets/moons are KEPLER. Ships/missiles are ACTIVE. Without this, the engine doesn't know which code path to use for each object. |
| `parent_body_id` | `BIGINT REFERENCES local_objects` | `NULL` | The dominant gravity source. Earth for ISS, Sun for Earth, Jupiter for Io. Needed for CR3BP — you must know which body is "parent" to compute the primary gravity vector. Also determines SOI membership. |
| `grandparent_body_id` | `BIGINT REFERENCES local_objects` | `NULL` | The parent's parent. Sun for anything orbiting a planet. NULL for things orbiting the Sun directly. This is the second body in CR3BP. Without it, no Lagrange points. |
| `thrust_x` | `BIGINT` | `0` | Player-commanded thrust acceleration X (mm/s²), separate from gravitational acceleration. |
| `thrust_y` | `BIGINT` | `0` | Player-commanded thrust acceleration Y (mm/s²). |
| `thrust_z` | `BIGINT` | `0` | Player-commanded thrust acceleration Z (mm/s²). |
| `mu` | `FLOAT GENERATED ALWAYS AS (6.674e-11 * mass_man * power(10.0, mass_exp)) STORED` | — | Standard gravitational parameter (G×M) in m³/s². Pre-computed once on write, used every sub-step in gravity calculations. Avoids repeating the multiplication millions of times. |

**Reasoning for separating thrust from acceleration:** Currently `acc_x/y/z` is used for everything. Once gravity is computed, `acc` becomes the sum of gravity + thrust. Separating them means the tick function can overwrite `acc` with `gravity + thrust` each sub-step without losing the player's thrust command.

### Keplerian Orbital Elements (for KEPLER-mode objects only)

| Column | Type | Why |
|---|---|---|
| `kepler_a_mm` | `BIGINT` | Semi-major axis in mm. Defines the size of the ellipse. In mm for consistency with the position coordinate system. |
| `kepler_e` | `FLOAT` | Eccentricity (0–1). Defines the shape. Float because it's a dimensionless ratio with no precision concerns. |
| `kepler_i_rad` | `FLOAT` | Inclination in radians. Tilt of orbital plane relative to the reference plane (ecliptic). |
| `kepler_loan_rad` | `FLOAT` | Longitude of ascending node in radians. Rotation of the orbital plane around the Z axis. |
| `kepler_aop_rad` | `FLOAT` | Argument of periapsis in radians. Rotation of the ellipse within the orbital plane. |
| `kepler_ma0_rad` | `FLOAT` | Mean anomaly at epoch in radians. Where on the ellipse the object was at the reference time. |
| `kepler_epoch_ms` | `BIGINT` | Epoch timestamp in milliseconds since game start. Integer to avoid timestamp arithmetic complexity in tight loops. |
| `kepler_period_sec` | `BIGINT` | Orbital period in seconds. Pre-computed from `2π√(a³/μ_parent)`. Used to compute mean anomaly at any time without recomputing. |

> **Why all 7 Keplerian elements?** These are the minimum set to fully describe any elliptical orbit in 3D. With fewer, you can't reconstruct the position. With more, you have redundancy.

### Previous Acceleration (for Velocity Verlet)

| Column | Type | Why |
|---|---|---|
| `acc_prev_x` | `BIGINT DEFAULT 0` | Previous tick's X acceleration. Velocity Verlet needs both old and new acceleration to average them for the velocity update. |
| `acc_prev_y` | `BIGINT DEFAULT 0` | Previous tick's Y acceleration. |
| `acc_prev_z` | `BIGINT DEFAULT 0` | Previous tick's Z acceleration. |

### Hill Sphere (for massive bodies)

| Column | Type | Why |
|---|---|---|
| `hill_radius_m` | `FLOAT` | Hill sphere radius. Computed from semi-major axis, own mass, and parent mass. Set at seed time or via trigger. Defines the sphere of gravitational dominance. Used for: (a) determining which body an active object orbits, (b) computing the adaptive sub-step size, (c) detecting SOI transitions. |

> **Why not a generated column?** Hill radius depends on the parent body's mass, which is in a different row. PostgreSQL generated columns can only reference the current row. Must be computed at insert/update time.

---

## Part 2: SQL Function — `kepler_position(body_id, time_ms)`

**Returns:** `pos_x_mm BIGINT, pos_y_mm BIGINT, pos_z_mm BIGINT`

**What it does:** Given a KEPLER-mode object and a simulation time, computes the exact 3D position from the orbital elements.

**Why it's needed:** Kepler bodies don't use integration. Their position is a pure function of time. This function is called at every sub-step to determine where planets/moons are so that active objects can compute gravity toward them.

### Algorithm

1. **Compute mean anomaly:**
   ```
   M = ma0 + 2π × (t - epoch) / period
   ```

2. **Solve Kepler's equation** `M = E - e×sin(E)` using 6 iterations of Newton-Raphson:
   ```
   E_next = E - (E - e×sin(E) - M) / (1 - e×cos(E))
   ```
   Six iterations gives <10⁻¹² error for any eccentricity below 0.99. Sufficient for all solar system bodies.

3. **Compute true anomaly:**
   ```
   ν = 2 × atan2(√(1+e) × sin(E/2), √(1-e) × cos(E/2))
   ```

4. **Compute radius:**
   ```
   r = a × (1 - e × cos(E))
   ```

5. **Compute position in orbital plane:**
   ```
   x_orb = r × cos(ν)
   y_orb = r × sin(ν)
   ```

6. **Rotate** by argument of periapsis, inclination, and longitude of ascending node to get 3D position relative to parent.

7. **Add parent position** (recursive: parent is also a Kepler body, so call `kepler_position` for it — but since parents are always "higher" in the hierarchy, this terminates at the Sun which is at origin).

### Implementation Notes

- Pure math — trig functions, arithmetic, a 6-iteration loop.
- PL/pgSQL handles this fine. No table mutations, just computation.
- Called as a scalar function in the gravity UPDATE's FROM clause.

---

## Part 3: SQL Function — `compute_substep_dt(total_seconds)`

**Returns:** `INTEGER` — the global sub-step size in seconds.

**What it does:** Examines all ACTIVE objects, computes each one's ideal sub-step from the tidal gradient at its current position, and returns the minimum (clamped to a floor).

**Why it's needed:** Adaptive sub-stepping. A turn with all ships in deep space uses large sub-steps (fast turn). A turn with a ship in LEO uses small sub-steps (accurate turn). The engine adapts automatically.

### Algorithm

1. For each ACTIVE object, compute distance to parent body (in metres).
2. Compute local orbital timescale:
   ```
   T_local = 2π × sqrt(r³ / parent.mu)
   ```
3. Ideal sub-step:
   ```
   dt_ideal = T_local / 100
   ```
   (resolve 1% of local orbit per step)
4. Clamp:
   ```
   dt = GREATEST(1, LEAST(360, dt_ideal))
   ```
5. Return `MIN(dt)` across all active objects.

### Reasoning

- **Why 1% of local orbit:** This is the standard accuracy heuristic for Velocity Verlet. At 100 steps per orbit, energy error stays below ~10⁻⁶ per orbit. Slingshot periapsis passages naturally get small sub-steps because the local orbital period shrinks as `r` decreases.
- **Why clamp to [1, 360]:** Floor of 1 second prevents absurdly small steps if an object clips a body's surface. Ceiling of 360 seconds (6 minutes) prevents wasteful precision in deep space where the Sun's gravity changes negligibly.

---

## Part 4: SQL Function — `eval_kepler_cache(time_ms)`

**Returns:** Populates a temporary table `kepler_cache(body_id, px, py, pz, mu)` with the positions and gravitational parameters of all KEPLER-mode bodies at the given time.

**Why it's needed:** Every sub-step, active objects need to know where the planets are. Rather than calling `kepler_position` separately for each active object's parent and grandparent (redundant — many objects share the same parent), evaluate all Kepler bodies once and cache the results.

### Implementation Notes

- Temporary tables in PostgreSQL are session-local, don't generate WAL, and are fast to populate.
- The gravity UPDATE joins against this table instead of recomputing Kepler positions per row.

---

## Part 5: SQL Function — `interpolate_kepler_cache(t_start_ms, t_end_ms, fraction)`

**Returns:** Updates `kepler_cache` positions by linear interpolation between start and end positions.

**Why it's needed:** Evaluating Kepler positions involves trig functions (sin, cos, atan2) for each of ~60 bodies. Over a 1-hour tick with 60 sub-steps, that's 3,600 trig evaluations. Since planets barely move in one hour (Earth moves 0.04° per hour), evaluating Kepler at `t_start` and `t_end` and linearly interpolating in between is nearly exact and much cheaper.

### Algorithm

1. Before the sub-step loop: evaluate full Kepler at `t_start` → `cache_start`, evaluate at `t_end` → `cache_end`.
2. Each sub-step:
   ```
   pos = cache_start + fraction × (cache_end - cache_start)
   ```
   where `fraction = (t_now - t_start) / (t_end - t_start)`.
3. This is a simple arithmetic operation per body per sub-step instead of a trig evaluation.

### Error Bound

Over 1 hour, Earth moves ~107,000 km on a curve. The straight-line interpolation error (chord vs arc) is ~0.003 km. Completely negligible.

---

## Part 6: SQL Function — `compute_gravity_cr3bp()`

**Returns:** Updates `acc_x, acc_y, acc_z` on all ACTIVE objects.

**What it does:** For each active object, computes gravitational acceleration from its parent body and grandparent body (CR3BP), adds player thrust, and writes the total acceleration.

**Why it's needed:** This is the core physics. Called twice per sub-step (once at old position for the first half of Verlet, once at new position for the second half).

### Algorithm

```sql
UPDATE local_objects active
SET
    acc_x = thrust_x + grav_parent_x + grav_grandparent_x,
    acc_y = thrust_y + grav_parent_y + grav_grandparent_y,
    acc_z = thrust_z + grav_parent_z + grav_grandparent_z
FROM
    kepler_cache parent,
    kepler_cache grandparent
WHERE
    active.orbit_mode = 'ACTIVE'
    AND parent.body_id = active.parent_body_id
    AND grandparent.body_id = active.grandparent_body_id
```

Where each gravity component expands to:

```
grav_parent_x = -parent.mu × (active.pos_x/1000.0 - parent.px)
                / power(r_parent_squared, 1.5)
```

### Unit Handling

- Positions in mm → convert to metres for gravity calc (`/1000`)
- `mu` is in m³/s²
- Result is m/s² → multiply by 1000 to get mm/s² for storage as BIGINT
- All done in the SQL expression

### Performance

One bulk UPDATE with two JOINs. PostgreSQL scans `local_objects` once, does two index lookups into `kepler_cache` per row, computes the math, writes the result. This is what SQL is good at.

---

## Part 7: SQL Function — `verlet_position_step(dt_sec)`

**Returns:** Updates `pos_x, pos_y, pos_z` on all ACTIVE objects.

**What it does:** The position half of Velocity Verlet:

```
pos += vel × dt + ½ × acc × dt²
```

### Why Separate From Velocity

Velocity Verlet requires:
1. Position update
2. Gravity recalculation (at new position)
3. Velocity update

These must be separate SQL statements because the gravity recalculation between them reads the new positions.

### Integer Arithmetic Safety

All values are BIGINT (mm, mm/s, mm/s²). The products `vel_x × dt` and `acc_x × dt × dt` stay within BIGINT range because:
- Velocities max at ~60 km/s (60,000,000 mm/s)
- `dt` maxes at 360s
- Product: ~2.16 × 10¹⁰ — well within BIGINT (max 9.2 × 10¹⁸)

---

## Part 8: SQL Function — `verlet_velocity_step(dt_sec)`

**Returns:** Updates `vel_x, vel_y, vel_z` on all ACTIVE objects.

**What it does:** The velocity half of Velocity Verlet:

```
vel += ½ × (acc_old + acc_new) × dt
```

### Why It Needs Both Old and New Acceleration

This is what makes Verlet superior to Euler. Averaging the acceleration at the start and end of the step accounts for the fact that gravity changed during the step. For orbit accuracy, this is essential.

### Implementation

Uses `acc_prev_x/y/z` columns to store the acceleration before the position update. Each sub-step:

1. Copy current `acc` to `acc_prev`
2. Update position (Part 7)
3. Compute new `acc` from gravity (Part 6)
4. Velocity update uses `(acc_prev + acc) / 2`

---

## Part 9: SQL Function — `check_soi_transitions()`

**Returns:** Updates `parent_body_id` and `grandparent_body_id` for any active objects that have crossed an SOI boundary.

**What it does:** After all sub-steps are complete, checks whether any active object is now closer to a different massive body than its current parent (and within that body's Hill sphere).

### Why After All Sub-steps, Not During

SOI transitions mid-tick would require re-assigning parents and recomputing gravity sources inside the sub-step loop, adding complexity. Since SOI boundaries are large (Earth's Hill sphere is 1.5 million km), an object can't transit multiple SOIs in a single tick. Checking once at the end is sufficient.

### Algorithm

1. For each ACTIVE object, compute distance to all massive bodies (KEPLER-mode objects).
2. Find the closest body whose Hill sphere contains the object.
3. If different from current parent, update `parent_body_id` and set `grandparent_body_id` to the new parent's parent.
4. PostGIS `ST_3DDWithin` can accelerate this by pre-filtering to bodies within plausible range.

### Edge Case: Hysteresis

An object exactly at an SOI boundary could flip-flop between parents on consecutive ticks. Solution: only switch parent if the object is **10% inside** the new SOI. This prevents oscillation.

---

## Part 10: SQL Function — `proc_tick_universe(total_seconds_int)`

**Returns:** `VOID`. Advances the entire simulation by the requested duration.

**What it does:** The master function that orchestrates everything. Called once per game turn.

### Algorithm

```
1.  dt = compute_substep_dt(total_seconds)
2.  num_steps = total_seconds / dt
3.  Evaluate kepler_cache at t_start and t_end
4.  Save current acc as acc_prev for all ACTIVE objects

5.  FOR step_i IN 1..num_steps:
        fraction = step_i / num_steps

        a. interpolate_kepler_cache(fraction)
        b. verlet_position_step(dt)          ← move with old acc
        c. compute_gravity_cr3bp()           ← get new acc at new position
        d. verlet_velocity_step(dt)          ← update vel with avg of old + new acc
        e. Copy current acc to acc_prev      ← prepare for next step

6.  Write final Kepler positions to local_objects for massive bodies
7.  check_soi_transitions()
8.  sync_grid_all()
```

### Reasoning

- **Ordering:** This is the canonical Velocity Verlet sequence. Position moves first (using old acceleration), then gravity is recalculated at the new position, then velocity is updated using the average of old and new acceleration. This preserves the symplectic (energy-conserving) property.
- **One master function:** The player (or API) calls `SELECT proc_tick_universe(3600)` for a 1-hour turn. Everything happens inside one transaction. If anything fails, the entire tick rolls back — no partial universe state.

### Performance Estimate

| Step | Cost (10K active, 60 massive, 1-hour tick, 60s sub-steps) |
|---|---|
| Kepler evaluation (60 bodies × 2) | <1ms |
| Sub-step loop (60 iterations × 10K UPDATE) | ~1–3s |
| SOI check (10K × nearest body) | ~50ms with PostGIS index |
| Grid sync (10K upsert) | ~50ms |
| **Total** | **~1–4 seconds per turn** |

For a 1-day tick at 60s sub-steps (1,440 iterations): **~25–60 seconds**. Acceptable for a turn-based game with a progress indicator.

---

## Part 11: SQL Function — `preview_trajectory(object_id, total_seconds, num_points)`

**Returns:** A table of `(time_sec, pos_x_mm, pos_y_mm, pos_z_mm, vel_x, vel_y, vel_z)`

**What it does:** Simulates a single object forward in time **without modifying the database**. Returns a trajectory for the UI to render.

**Why it's needed:** Players need to preview their maneuver before committing to a turn. _"If I set thrust to X for 2 hours, where do I end up?"_ This must be fast (<500ms) and non-destructive.

### Algorithm

Same as the main tick loop but:
- Only computes one object (not all 10,000)
- Uses local PL/pgSQL variables instead of UPDATE statements
- Samples position every `total_seconds / num_points` and appends to the return set
- Does **NOT** write to `local_objects`

### Performance

Pure computation with no I/O. Returns `SETOF RECORD`. A single-ship slingshot preview at 2s sub-steps for 2 hours = 3,600 steps ≈ **~100ms**. Instant feedback.

---

## Part 12: Energy Conservation Diagnostic

**Not a standalone function — a check built into `proc_tick_universe`.**

After the sub-step loop completes, for each active object, compute specific orbital energy:

```
E = v²/2 - mu_parent/r
```

Compare to the energy at the start of the tick (saved before the loop). If the relative error exceeds a threshold (e.g., 10⁻⁴), log a warning.

### Optional Automatic Refinement

If energy error exceeds threshold:
1. Halve the sub-step size
2. Re-run the tick from the start of the close approach
3. Repeat until accurate enough

**Why:** This is the ultimate accuracy check. If energy is conserved, the integration is correct. If not, the sub-steps were too large. For slingshot maneuvers, this catches cases where the adaptive sub-step wasn't small enough at periapsis.

**Player impact:** Most turns pass on the first attempt. Only periapsis passages might need refinement. The player always gets trustworthy results without manually tuning step sizes.

---

## Seed Data Changes

The seed script needs updating to provide:

- `orbit_mode = 'KEPLER'` for all planets/moons
- `parent_body_id` (Moon → Earth, Io → Jupiter, Earth → Sun, etc.)
- `grandparent_body_id` (Moon → Sun, Io → Sun, Earth → NULL, etc.)
- Full Keplerian orbital elements for each body
- Correct `mu` values (derived from mass, generated column)
- `hill_radius_m` for each massive body

---

## Dependency Order for Implementation

| Phase | Functions | Depends on |
|---|---|---|
| 1 | Schema changes (new columns) | Nothing |
| 2 | `kepler_position` | New Kepler columns |
| 3 | `eval_kepler_cache`, `interpolate_kepler_cache` | `kepler_position` |
| 4 | `compute_gravity_cr3bp` | `kepler_cache` |
| 5 | `verlet_position_step`, `verlet_velocity_step` | Thrust/acc columns |
| 6 | `compute_substep_dt` | Parent/Hill sphere columns |
| 7 | `check_soi_transitions` | Hill sphere, parent columns |
| 8 | `proc_tick_universe` | Everything above |
| 9 | `preview_trajectory` | Everything above (read-only variant) |
| 10 | Energy diagnostic | Integrated into Phase 8 |

---

## What the Player Experiences

1. Player sets thrust vector on their ship(s).
2. Player clicks **"Execute Turn — 1 Hour"**.
3. API calls `proc_tick_universe(3600)`.
4. Engine computes adaptive sub-step (e.g., 45 seconds based on the closest ship to any body).
5. ~80 sub-steps execute: Kepler interpolation → gravity → Verlet position → gravity again → Verlet velocity.
6. SOI transitions checked.
7. Grid synced.
8. Result returns in **~2–5 seconds**.
9. UI refreshes with new positions.
10. Player sees their ship on a new trajectory, planets have advanced, everything is physically consistent.
