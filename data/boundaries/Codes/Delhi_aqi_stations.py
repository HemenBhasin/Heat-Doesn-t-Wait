import re
import sys
import time
from urllib.parse import urljoin
from bs4 import BeautifulSoup
import pandas as pd
import requests

# Prevent Windows cp1252 console crashes on special characters
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE_URL = "https://aqi.delhi.gov.in/stations"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}

LAT_MIN, LAT_MAX = 28.38, 28.90
LON_MIN, LON_MAX = 76.82, 77.36


def extract_coords_from_html(html: str):
    """Extract (lat, lon) in decimal degrees from a station sub-page."""
    soup = BeautifulSoup(html, "html.parser")
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

    # Pattern 1: "28.7257° N, 77.2012° E" or "28.7257°N, 77.2012°E"
    deg_match = re.search(
        r"(\d{2}\.\d+)\s*°?\s*([NS])\s*[,;/]?\s*(\d{2}\.\d+)\s*°?\s*([EW])",
        text,
        flags=re.IGNORECASE,
    )
    if deg_match:
        lat = float(deg_match.group(1)) * (
            -1 if deg_match.group(2).upper() == "S" else 1
        )
        lon = float(deg_match.group(3)) * (
            -1 if deg_match.group(4).upper() == "W" else 1
        )
        return lat, lon

    # Pattern 2: "Coordinates" label followed by two decimal numbers
    coord_block = re.search(
        r"Coordinates[:\s]+(28\.\d{2,6})[^\d\-]+(7[67]\.\d{2,6})",
        text,
        flags=re.IGNORECASE,
    )
    if coord_block:
        return float(coord_block.group(1)), float(coord_block.group(2))

    # Pattern 3: Plain decimal pair near Delhi, e.g. "28.7257, 77.2012"
    dec_match = re.search(
        r"\b(28\.\d{3,6})\s*[,;/]\s*(7[67]\.\d{3,6})\b",
        text,
    )
    if dec_match:
        return float(dec_match.group(1)), float(dec_match.group(2))

    # Pattern 4: Map URLs / scripts containing lat/lon
    for tag in soup.find_all(["a", "iframe", "script"]):
        blob = " ".join(
            str(v)
            for v in [tag.get("href"), tag.get("src"), tag.string]
            if v
        )
        map_match = re.search(
            r"(?:q=|@|lat=|[?&]ll=|/dir/)?(28\.\d{3,6})[,/](7[67]\.\d{3,6})",
            blob,
        )
        if map_match:
            return float(map_match.group(1)), float(map_match.group(2))

    return None, None


def main(output_csv: str = "delhi_stations_coords.csv"):
    session = requests.Session()
    session.headers.update(HEADERS)

    resp = session.get(BASE_URL, timeout=20)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    stations_by_url = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if "/stations/" in href and not href.rstrip("/").endswith("/stations"):
            full_url = urljoin(BASE_URL, href)
            clean_url = full_url.split("?")[0].rstrip("/")
            name = " ".join(a.get_text(" ", strip=True).split())
            if clean_url not in stations_by_url and name:
                stations_by_url[clean_url] = name

    if not stations_by_url:
        raise RuntimeError("No station links found on /stations.")

    rows = []
    for url, name in stations_by_url.items():
        lat, lon = None, None
        try:
            page = session.get(url, timeout=20)
            page.raise_for_status()
            lat, lon = extract_coords_from_html(page.text)
        except requests.RequestException as exc:
            safe_name = name.encode("ascii", "replace").decode("ascii")
            print(f"[WARN] Failed fetching {safe_name} ({url}): {exc}")

        in_delhi = (
            lat is not None
            and lon is not None
            and (LAT_MIN <= lat <= LAT_MAX)
            and (LON_MIN <= lon <= LON_MAX)
        )
        if not in_delhi:
            safe_name = name.encode("ascii", "replace").decode("ascii")
            print(f"[CHECK] Missing or out-of-range coords for '{safe_name}': ({lat}, {lon})")
            lat, lon = None, None

        rows.append({
            "Station": name,
            "lat": lat,
            "lon": lon,
            "url": url,
        })
        time.sleep(0.35)

    df = pd.DataFrame(rows).drop_duplicates(subset=["Station"]).sort_values("Station")
    df.to_csv(output_csv, index=False, encoding="utf-8")

    found = df["lat"].notna().sum()
    print(f"Saved {len(df)} stations to '{output_csv}' ({found} with valid Delhi coordinates).")


if __name__ == "__main__":
    main()