"""Seed the Space Postgres Game with real Solar System objects.

Positions are placed along the +X axis at each body's mean orbital radius.
Velocities are placed along +Y at mean orbital speed.
All values converted to millimeters / mm-per-second / g-per-m³.
Mass stored as mantissa × 10^exponent (kg).

Usage:
    python seed_solar_system.py [--dsn "dbname=space_game"] [--reset]
"""

import argparse
from space import SpaceDB

# Conversion helpers
AU_MM = 149_597_870_700_000  # 1 AU in millimeters
KM_MM = 1_000_000            # 1 km in millimeters
KMS_MMS = 1_000_000          # 1 km/s in mm/s

# fmt: (id, name, type, pos_x_mm, vel_y_mm_s, mass_man, mass_exp, density_g_m3, temp_K)
# Mass = mass_man × 10^mass_exp  kg

OBJECTS = [
    # ── Sun ───────────────────────────────────────────────────────────
    (1, "Sun", "STATION",
     0, 0,
     1989, 27, 1_408_000, 5778),

    # ── Planets ───────────────────────────────────────────────────────
    (2, "Mercury", "ASTEROID",
     int(0.387 * AU_MM), int(47.36 * KMS_MMS),
     330, 21, 5_427_000, 440),

    (3, "Venus", "ASTEROID",
     int(0.723 * AU_MM), int(35.02 * KMS_MMS),
     4867, 21, 5_243_000, 737),

    (4, "Earth", "ASTEROID",
     int(1.000 * AU_MM), int(29.78 * KMS_MMS),
     5972, 21, 5_514_000, 288),

    (5, "Mars", "ASTEROID",
     int(1.524 * AU_MM), int(24.07 * KMS_MMS),
     6417, 20, 3_934_000, 210),

    (6, "Jupiter", "ASTEROID",
     int(5.203 * AU_MM), int(13.07 * KMS_MMS),
     1898, 24, 1_326_000, 165),

    (7, "Saturn", "ASTEROID",
     int(9.537 * AU_MM), int(9.68 * KMS_MMS),
     5683, 23, 687_000, 134),

    (8, "Uranus", "ASTEROID",
     int(19.191 * AU_MM), int(6.80 * KMS_MMS),
     8681, 22, 1_270_000, 76),

    (9, "Neptune", "ASTEROID",
     int(30.069 * AU_MM), int(5.43 * KMS_MMS),
     1024, 23, 1_638_000, 72),

    # ── Dwarf Planets ─────────────────────────────────────────────────
    (10, "Pluto", "ASTEROID",
     int(39.482 * AU_MM), int(4.74 * KMS_MMS),
     1303, 19, 1_860_000, 44),

    (11, "Ceres", "ASTEROID",
     int(2.767 * AU_MM), int(17.90 * KMS_MMS),
     9384, 17, 2_162_000, 168),

    (12, "Eris", "ASTEROID",
     int(67.78 * AU_MM), int(3.43 * KMS_MMS),
     166, 20, 2_520_000, 42),

    (13, "Haumea", "ASTEROID",
     int(43.13 * AU_MM), int(4.53 * KMS_MMS),
     4006, 18, 2_018_000, 50),

    (14, "Makemake", "ASTEROID",
     int(45.79 * AU_MM), int(4.42 * KMS_MMS),
     31, 20, 1_700_000, 44),

    (15, "Sedna", "ASTEROID",
     int(506.0 * AU_MM), int(1.04 * KMS_MMS),
     1, 21, 2_000_000, 12),

    # ── Earth's Moon ──────────────────────────────────────────────────
    (100, "Moon", "ASTEROID",
     int(1.000 * AU_MM + 384_400 * KM_MM), int(29.78 * KMS_MMS + 1.022 * KMS_MMS),
     7346, 19, 3_344_000, 250),

    # ── Mars Moons ────────────────────────────────────────────────────
    (110, "Phobos", "ASTEROID",
     int(1.524 * AU_MM + 9_376 * KM_MM), int(24.07 * KMS_MMS + 2.138 * KMS_MMS),
     1060, 13, 1_876_000, 233),

    (111, "Deimos", "ASTEROID",
     int(1.524 * AU_MM + 23_463 * KM_MM), int(24.07 * KMS_MMS + 1.351 * KMS_MMS),
     1476, 12, 1_471_000, 233),

    # ── Jupiter Moons (Galilean) ──────────────────────────────────────
    (120, "Io", "ASTEROID",
     int(5.203 * AU_MM + 421_700 * KM_MM), int(13.07 * KMS_MMS + 17.334 * KMS_MMS),
     8932, 19, 3_528_000, 130),

    (121, "Europa", "ASTEROID",
     int(5.203 * AU_MM + 671_100 * KM_MM), int(13.07 * KMS_MMS + 13.740 * KMS_MMS),
     4800, 19, 3_013_000, 102),

    (122, "Ganymede", "ASTEROID",
     int(5.203 * AU_MM + 1_070_400 * KM_MM), int(13.07 * KMS_MMS + 10.880 * KMS_MMS),
     1482, 20, 1_936_000, 110),

    (123, "Callisto", "ASTEROID",
     int(5.203 * AU_MM + 1_882_700 * KM_MM), int(13.07 * KMS_MMS + 8.204 * KMS_MMS),
     1076, 20, 1_834_000, 134),

    (124, "Amalthea", "ASTEROID",
     int(5.203 * AU_MM + 181_400 * KM_MM), int(13.07 * KMS_MMS + 26.57 * KMS_MMS),
     208, 16, 857_000, 165),

    # ── Saturn Moons ──────────────────────────────────────────────────
    (130, "Titan", "ASTEROID",
     int(9.537 * AU_MM + 1_221_870 * KM_MM), int(9.68 * KMS_MMS + 5.57 * KMS_MMS),
     1345, 20, 1_882_000, 94),

    (131, "Enceladus", "ASTEROID",
     int(9.537 * AU_MM + 238_042 * KM_MM), int(9.68 * KMS_MMS + 12.64 * KMS_MMS),
     108, 18, 1_610_000, 75),

    (132, "Mimas", "ASTEROID",
     int(9.537 * AU_MM + 185_520 * KM_MM), int(9.68 * KMS_MMS + 14.28 * KMS_MMS),
     375, 17, 1_150_000, 64),

    (133, "Tethys", "ASTEROID",
     int(9.537 * AU_MM + 294_619 * KM_MM), int(9.68 * KMS_MMS + 11.35 * KMS_MMS),
     617, 18, 984_000, 86),

    (134, "Dione", "ASTEROID",
     int(9.537 * AU_MM + 377_396 * KM_MM), int(9.68 * KMS_MMS + 10.03 * KMS_MMS),
     1095, 18, 1_478_000, 87),

    (135, "Rhea", "ASTEROID",
     int(9.537 * AU_MM + 527_108 * KM_MM), int(9.68 * KMS_MMS + 8.48 * KMS_MMS),
     2307, 18, 1_236_000, 76),

    (136, "Iapetus", "ASTEROID",
     int(9.537 * AU_MM + 3_560_820 * KM_MM), int(9.68 * KMS_MMS + 3.26 * KMS_MMS),
     1806, 18, 1_088_000, 130),

    (137, "Hyperion", "ASTEROID",
     int(9.537 * AU_MM + 1_481_009 * KM_MM), int(9.68 * KMS_MMS + 5.07 * KMS_MMS),
     562, 16, 544_000, 93),

    # ── Uranus Moons ──────────────────────────────────────────────────
    (140, "Miranda", "ASTEROID",
     int(19.191 * AU_MM + 129_390 * KM_MM), int(6.80 * KMS_MMS + 6.66 * KMS_MMS),
     659, 17, 1_200_000, 60),

    (141, "Ariel", "ASTEROID",
     int(19.191 * AU_MM + 190_900 * KM_MM), int(6.80 * KMS_MMS + 5.51 * KMS_MMS),
     1353, 18, 1_592_000, 60),

    (142, "Umbriel", "ASTEROID",
     int(19.191 * AU_MM + 266_000 * KM_MM), int(6.80 * KMS_MMS + 4.67 * KMS_MMS),
     1172, 18, 1_390_000, 75),

    (143, "Titania", "ASTEROID",
     int(19.191 * AU_MM + 435_910 * KM_MM), int(6.80 * KMS_MMS + 3.64 * KMS_MMS),
     3527, 18, 1_711_000, 70),

    (144, "Oberon", "ASTEROID",
     int(19.191 * AU_MM + 583_520 * KM_MM), int(6.80 * KMS_MMS + 3.15 * KMS_MMS),
     3014, 18, 1_630_000, 75),

    # ── Neptune Moons ─────────────────────────────────────────────────
    (150, "Triton", "ASTEROID",
     int(30.069 * AU_MM + 354_759 * KM_MM), int(5.43 * KMS_MMS + 4.39 * KMS_MMS),
     2139, 19, 2_061_000, 38),

    (151, "Nereid", "ASTEROID",
     int(30.069 * AU_MM + 5_513_400 * KM_MM), int(5.43 * KMS_MMS + 0.93 * KMS_MMS),
     31, 18, 1_500_000, 50),

    # ── Pluto Moons ───────────────────────────────────────────────────
    (160, "Charon", "ASTEROID",
     int(39.482 * AU_MM + 19_591 * KM_MM), int(4.74 * KMS_MMS + 0.21 * KMS_MMS),
     1586, 18, 1_702_000, 53),

    # ── Major Asteroids ───────────────────────────────────────────────
    (1000, "Vesta", "ASTEROID",
     int(2.362 * AU_MM), int(19.34 * KMS_MMS),
     2591, 17, 3_456_000, 170),

    (1001, "Pallas", "ASTEROID",
     int(2.773 * AU_MM), int(17.65 * KMS_MMS),
     204, 18, 2_810_000, 164),

    (1002, "Hygiea", "ASTEROID",
     int(3.142 * AU_MM), int(16.76 * KMS_MMS),
     832, 17, 2_060_000, 164),

    (1003, "Interamnia", "ASTEROID",
     int(3.064 * AU_MM), int(17.09 * KMS_MMS),
     399, 17, 1_980_000, 160),

    (1004, "Europa (asteroid)", "ASTEROID",
     int(3.095 * AU_MM), int(16.90 * KMS_MMS),
     236, 17, 1_500_000, 161),

    (1005, "Davida", "ASTEROID",
     int(3.168 * AU_MM), int(16.66 * KMS_MMS),
     38, 18, 2_000_000, 158),

    (1006, "Sylvia", "ASTEROID",
     int(3.490 * AU_MM), int(15.90 * KMS_MMS),
     148, 17, 1_290_000, 153),

    (1007, "Juno", "ASTEROID",
     int(2.670 * AU_MM), int(17.93 * KMS_MMS),
     20, 18, 3_200_000, 163),

    (1008, "Psyche", "ASTEROID",
     int(2.921 * AU_MM), int(17.34 * KMS_MMS),
     229, 17, 3_780_000, 163),

    (1009, "Eros", "ASTEROID",
     int(1.458 * AU_MM), int(24.36 * KMS_MMS),
     6690, 12, 2_670_000, 227),

    (1010, "Bennu", "ASTEROID",
     int(1.126 * AU_MM), int(28.03 * KMS_MMS),
     73, 9, 1_190_000, 270),

    (1011, "Ryugu", "ASTEROID",
     int(1.190 * AU_MM), int(27.31 * KMS_MMS),
     450, 9, 1_190_000, 250),

    (1012, "Itokawa", "ASTEROID",
     int(1.324 * AU_MM), int(25.87 * KMS_MMS),
     351, 8, 1_950_000, 206),

    # ── Notable Comets / TNOs ─────────────────────────────────────────
    (2000, "Halley's Comet", "ASTEROID",
     int(17.83 * AU_MM), int(0.91 * KMS_MMS),
     22, 13, 600_000, 170),

    (2001, "67P/Churyumov-Gerasimenko", "ASTEROID",
     int(3.463 * AU_MM), int(15.82 * KMS_MMS),
     9982, 9, 533_000, 205),

    (2002, "Quaoar", "ASTEROID",
     int(43.69 * AU_MM), int(4.52 * KMS_MMS),
     12, 20, 1_990_000, 44),

    (2003, "Orcus", "ASTEROID",
     int(39.17 * AU_MM), int(4.75 * KMS_MMS),
     641, 18, 1_530_000, 44),

    (2004, "Gonggong", "ASTEROID",
     int(67.33 * AU_MM), int(3.62 * KMS_MMS),
     175, 19, 1_740_000, 35),
]


def seed(dsn: str, reset: bool = False):
    SpaceDB.ensure_database(dsn)
    db = SpaceDB(dsn)
    db.create_schema()

    if reset:
        for obj in OBJECTS:
            db.delete_object(obj[0])
        print("Cleared existing solar system objects.")

    created = 0
    skipped = 0
    for obj_id, name, obj_type, pos_x, vel_y, mass_man, mass_exp, density, temp in OBJECTS:
        existing = db.get_object(obj_id)
        if existing:
            skipped += 1
            continue
        try:
            db.create_object(
                object_id=obj_id,
                name=name,
                object_type=obj_type,
                pos=(pos_x, 0, 0),
                vel=(0, vel_y, 0),
                mass_man=mass_man,
                mass_exp=mass_exp,
                density_g_m3=density,
                object_temp=temp,
            )
            created += 1
            print(f"  ✓ {name} (id={obj_id}, mass={mass_man}e{mass_exp} kg)")
        except Exception as e:
            print(f"  ✗ {name} (id={obj_id}): {e}")

    db.close()
    print(f"\nDone: {created} created, {skipped} skipped (already exist).")
    print(f"Total solar system objects: {len(OBJECTS)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed Solar System into Space Postgres Game")
    parser.add_argument("--dsn", default="dbname=space_game", help="libpq connection string")
    parser.add_argument("--reset", action="store_true", help="Delete and re-create all seed objects")
    args = parser.parse_args()
    seed(args.dsn, args.reset)
