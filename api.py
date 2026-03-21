"""Flask REST API for the Space Postgres Game."""

import os
import json
import decimal
import datetime
from flask import Flask, request, jsonify, render_template, g
from space import SpaceDB

app = Flask(__name__)

DSN = os.environ.get("SPACE_DSN", "dbname=space_game")


class SpaceEncoder(json.JSONEncoder):
    """Handle datetime, Decimal, memoryview, and other DB types."""
    def default(self, obj):
        if isinstance(obj, datetime.datetime):
            return obj.isoformat()
        if isinstance(obj, datetime.date):
            return obj.isoformat()
        if isinstance(obj, decimal.Decimal):
            return float(obj)
        if isinstance(obj, (bytes, memoryview)):
            return None  # WKB geometry blobs – not useful in JSON
        return super().default(obj)


app.json_provider_class = None  # disable default, use encoder below
app.json = None  # reset


# Flask 2.3+ uses app.json_provider_class; for broad compat, override json_encoder
try:
    # Flask >= 2.3
    from flask.json.provider import DefaultJSONProvider

    class CustomProvider(DefaultJSONProvider):
        def default(self, obj):
            if isinstance(obj, datetime.datetime):
                return obj.isoformat()
            if isinstance(obj, datetime.date):
                return obj.isoformat()
            if isinstance(obj, decimal.Decimal):
                return float(obj)
            if isinstance(obj, (bytes, memoryview)):
                return None
            return super().default(obj)

    app.json_provider_class = CustomProvider
    app.json = CustomProvider(app)
except ImportError:
    app.json_encoder = SpaceEncoder


def get_db() -> SpaceDB:
    if "db" not in g:
        g.db = SpaceDB(dsn=DSN)
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _clean_row(row: dict) -> dict:
    """Strip WKB geometry from a row dict for JSON safety."""
    if row and "geom" in row:
        row["geom"] = None
    return row


def _clean_rows(rows: list[dict]) -> list[dict]:
    return [_clean_row(r) for r in rows]


# ------------------------------------------------------------------
# UI
# ------------------------------------------------------------------

@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


# ------------------------------------------------------------------
# Schema management
# ------------------------------------------------------------------

@app.route("/schema", methods=["POST"])
def init_schema():
    SpaceDB.ensure_database(DSN)
    get_db().create_schema()
    return jsonify({"status": "schema created"}), 201


@app.route("/schema", methods=["DELETE"])
def reset_schema():
    db = get_db()
    db.drop_schema()
    db.create_schema()
    return jsonify({"status": "schema reset"}), 200


# ------------------------------------------------------------------
# Object CRUD
# ------------------------------------------------------------------

@app.route("/objects", methods=["GET"])
def list_objects():
    obj_type = request.args.get("type", None)
    rows = get_db().list_objects(obj_type if obj_type else None)
    return jsonify(_clean_rows(rows))


@app.route("/objects/<int:object_id>", methods=["GET"])
def get_object(object_id):
    obj = get_db().get_object(object_id)
    if obj is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(_clean_row(obj))


@app.route("/objects", methods=["POST"])
def create_object():
    d = request.get_json(force=True)
    obj = get_db().create_object(
        object_id=d["id"],
        name=d["name"],
        object_type=d.get("type", "SHIP"),
        pos=tuple(d.get("pos", [0, 0, 0])),
        vel=tuple(d.get("vel", [0, 0, 0])),
        acc=tuple(d.get("acc", [0, 0, 0])),
        mass_kg=d.get("mass_kg", 1000),
        density_g_m3=d.get("density_g_m3", 1_000_000),
        object_temp=d.get("object_temp", 293),
    )
    return jsonify(_clean_row(obj)), 201


@app.route("/objects/<int:object_id>", methods=["DELETE"])
def delete_object(object_id):
    ok = get_db().delete_object(object_id)
    if not ok:
        return jsonify({"error": "not found"}), 404
    return jsonify({"status": "deleted"}), 200


# ------------------------------------------------------------------
# Controls
# ------------------------------------------------------------------

@app.route("/objects/<int:object_id>/acceleration", methods=["PUT"])
def set_acceleration(object_id):
    d = request.get_json(force=True)
    get_db().set_acceleration(object_id, (d["x"], d["y"], d["z"]))
    return jsonify({"status": "acceleration set"})


@app.route("/objects/<int:object_id>/velocity", methods=["PUT"])
def set_velocity(object_id):
    d = request.get_json(force=True)
    get_db().set_velocity(object_id, (d["x"], d["y"], d["z"]))
    return jsonify({"status": "velocity set"})


@app.route("/objects/<int:object_id>/position", methods=["PUT"])
def set_position(object_id):
    d = request.get_json(force=True)
    get_db().set_position(object_id, (d["x"], d["y"], d["z"]))
    return jsonify({"status": "position set"})


@app.route("/objects/<int:object_id>/temperature", methods=["PUT"])
def set_temperature(object_id):
    d = request.get_json(force=True)
    get_db().set_temperature(object_id, d["temp_k"])
    return jsonify({"status": "temperature set"})


# ------------------------------------------------------------------
# Physics tick
# ------------------------------------------------------------------

@app.route("/tick", methods=["POST"])
def tick_all():
    d = request.get_json(silent=True) or {}
    dt = d.get("dt", 1)
    get_db().tick_all(dt)
    return jsonify({"status": "ticked all", "dt": dt})


@app.route("/objects/<int:object_id>/tick", methods=["POST"])
def tick_object(object_id):
    d = request.get_json(silent=True) or {}
    dt = d.get("dt", 1)
    get_db().tick(object_id, dt)
    return jsonify({"status": "ticked", "object_id": object_id, "dt": dt})


# ------------------------------------------------------------------
# Spatial queries
# ------------------------------------------------------------------

@app.route("/objects/<int:object_id>/nearby", methods=["GET"])
def find_nearby(object_id):
    range_m = request.args.get("range_m", 50000, type=float)
    rows = get_db().find_nearby(object_id, range_m)
    return jsonify(_clean_rows(rows))


@app.route("/nearby", methods=["GET"])
def find_nearby_point():
    x = request.args.get("x", 0, type=int)
    y = request.args.get("y", 0, type=int)
    z = request.args.get("z", 0, type=int)
    range_m = request.args.get("range_m", 50000, type=float)
    rows = get_db().find_nearby_point((x, y, z), range_m)
    return jsonify(_clean_rows(rows))


@app.route("/objects/<int:object_id>/grid", methods=["GET"])
def get_grid(object_id):
    grid = get_db().get_grid_position(object_id)
    if grid is None:
        return jsonify({"error": "not found"}), 404
    return jsonify(grid)


@app.route("/distance", methods=["GET"])
def distance():
    a = request.args.get("a", type=int)
    b = request.args.get("b", type=int)
    if a is None or b is None:
        return jsonify({"error": "provide ?a=ID&b=ID"}), 400
    d = get_db().distance_between(a, b)
    if d is None:
        return jsonify({"error": "not found"}), 404
    return jsonify({"a": a, "b": b, "distance_m": d})


@app.route("/ir", methods=["GET"])
def ir_sweep():
    min_temp = request.args.get("min_temp", 500, type=int)
    rows = get_db().find_hot_objects(min_temp)
    return jsonify(_clean_rows(rows))


# ------------------------------------------------------------------
# Health
# ------------------------------------------------------------------

@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "ok", "service": "space-postgres-game"})


if __name__ == "__main__":
    SpaceDB.ensure_database(DSN)
    db = SpaceDB(DSN)
    db.create_schema()
    db.close()
    print(f"Listening on http://127.0.0.1:5009  (DSN: {DSN})")
    app.run(debug=True, port=5009)
