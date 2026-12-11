"""Backend for Heat Doesn't Wait.

Reads the ward data produced by data/boundaries/Codes/Interpolation_AQI_ward.py
(wards_aqi_temp.csv) and serves a summary of what needs to be done for each ward.

Run:  python app.py        (starts on http://127.0.0.1:8000)
"""
import csv
import os
import re
import statistics
import threading
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, jsonify, request

from summary import build_report_text, build_summary

DEFAULT_CSV = (
    Path(__file__).resolve().parent.parent
    / "data" / "boundaries" / "processed" / "wards_aqi_temp.csv"
)
CSV_PATH = Path(os.environ.get("WARDS_CSV", DEFAULT_CSV))

app = Flask(__name__)

_lock = threading.Lock()
_cache = {"mtime": None, "by_id": {}, "by_name": {}, "cutoff": None}


class WardNotFound(Exception):
    pass


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN -> None


def _name_key(name):
    return re.sub(r"[^A-Z0-9]", "", str(name).upper())


def _load():
    """Load the CSV. It is re-read automatically whenever the file changes,
    so running the Python data script again updates the website."""
    mtime = CSV_PATH.stat().st_mtime  # raises FileNotFoundError if missing
    with _lock:
        if _cache["mtime"] == mtime:
            return _cache
        by_id, by_name = {}, {}
        with open(CSV_PATH, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                ward_id = _num(row.get("Ward No."))
                if ward_id is None:
                    continue
                population = _num(row.get("Total Population"))
                ward = {
                    "ward_id": int(ward_id),
                    "ward_name": (row.get("Ward Name") or "").strip(),
                    "zone": (row.get("Zone Name") or "").strip(),
                    "population": int(population) if population is not None else None,
                    "aqi": _num(row.get("interpolated_aqi")),
                    "temperature_c": _num(row.get("temp_c")),
                }
                by_id[ward["ward_id"]] = ward
                by_name[_name_key(ward["ward_name"])] = ward
        populations = [w["population"] for w in by_id.values() if w["population"]]
        _cache.update(
            mtime=mtime,
            by_id=by_id,
            by_name=by_name,
            cutoff=statistics.quantiles(populations, n=4)[2] if len(populations) >= 4 else None,
        )
        return _cache


def _ward_payload(ward_id):
    """Find the ward and build its full summary. Used by both routes."""
    data = _load()

    # Match by ward name first (safe when numbering differs between sources),
    # then fall back to the ward number.
    name = request.args.get("name", "")
    ward = data["by_name"].get(_name_key(name)) if name else None
    matched_by = "ward_name"
    if ward is None:
        ward = data["by_id"].get(ward_id)
        matched_by = "ward_number"
    if ward is None:
        raise WardNotFound(f"No pulled data found for ward {ward_id}.")

    updated = datetime.fromtimestamp(data["mtime"]).strftime("%d %b %Y, %H:%M")
    note = f"Based on the AQI and temperature pulled by the data script (last updated {updated})."
    if matched_by == "ward_number" and name and _name_key(name) != _name_key(ward["ward_name"]):
        note += f' Matched by ward number; the pulled data calls this ward "{ward["ward_name"].title()}".'

    return {
        "ward_id": ward["ward_id"],
        "ward_name": ward["ward_name"],
        "zone": ward["zone"],
        "population": ward["population"],
        "matched_by": matched_by,
        "data_note": note,
        **build_summary(ward, data["cutoff"]),
    }


@app.errorhandler(FileNotFoundError)
def _missing_file(_):
    return jsonify(error=(
        "Ward data file not found. Run Interpolation_AQI_ward.py first "
        "to create wards_aqi_temp.csv."
    )), 503


@app.errorhandler(WardNotFound)
def _ward_not_found(err):
    return jsonify(error=str(err)), 404


@app.get("/api/health")
def health():
    return jsonify(status="ok")


@app.get("/api/wards/<int:ward_id>/summary")
def ward_summary(ward_id):
    return jsonify(_ward_payload(ward_id))


@app.get("/api/wards/temperatures")
def ward_temperatures():
    data = _load()
    return jsonify(wards=[
        {
            "ward_id": ward["ward_id"],
            "ward_name": ward["ward_name"],
            "temperature_c": ward["temperature_c"],
        }
        for ward in data["by_id"].values()
    ])


@app.get("/api/wards/<int:ward_id>/report.txt")
def ward_report(ward_id):
    payload = _ward_payload(ward_id)
    generated_at = datetime.now().strftime("%d %b %Y, %H:%M")
    safe_name = re.sub(r"[^A-Za-z0-9]+", "_", payload["ward_name"]).strip("_")
    return Response(
        build_report_text(payload, generated_at),
        mimetype="text/plain",
        headers={
            "Content-Type": "text/plain; charset=utf-8",
            "Content-Disposition": f'attachment; filename="Ward_{payload["ward_id"]}_{safe_name}_Report.txt"',
        },
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 8000)))
