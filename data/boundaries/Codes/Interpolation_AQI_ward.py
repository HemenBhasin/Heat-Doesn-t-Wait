from io import StringIO
from pathlib import Path
import geopandas as gpd  # pyright: ignore[reportMissingModuleSource]
import numpy as np
import pandas as pd
import requests
from scipy.spatial import cKDTree
from shapely.geometry import Point

CODE_DIR = Path(__file__).resolve().parent
RAW_DIR = CODE_DIR.parent / "raw"
OUT_DIR = CODE_DIR.parent / "processed"
OUT_DIR.mkdir(parents=True, exist_ok=True)

GEOJSON_PATH = RAW_DIR / "Delhi_Wards.geojson"
COORDS_CSV = RAW_DIR / "delhi_stations_coords.csv"
POP_CSV = RAW_DIR / "Ward No.,Ward Name,Total Population.csv"
ZONES_CSV = RAW_DIR / "delhi_zones.csv"  # Optional: adds Zone Name if present

STATIONS_URL = "https://aqi.delhi.gov.in/stations"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

# Optional override if auto-detection does not pick your GeoJSON's ward-number column
WARD_ID_COL = None


def detect_ward_id_col(gdf: gpd.GeoDataFrame):
  if WARD_ID_COL is not None and WARD_ID_COL in gdf.columns:
    return WARD_ID_COL
  for col in gdf.columns:
    norm = col.lower().replace("_", "").replace(" ", "").replace(".", "")
    if norm in {"wardno", "wardnumber", "wardid", "wardcode"}:
      return col
  return None


def detect_ward_name_col(gdf: gpd.GeoDataFrame):
  for col in gdf.columns:
    norm = col.lower().replace("_", "").replace(" ", "").replace(".", "")
    if norm in {"wardname", "name"}:
      return col
  return None


def get_live_station_aqi(url: str = STATIONS_URL) -> pd.DataFrame:
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
          "AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/131.0.0.0 Safari/537.36"
      )
  }
  resp = requests.get(url, headers=headers, timeout=20)
  resp.raise_for_status()

  tables = pd.read_html(StringIO(resp.text))
  if not tables:
    raise ValueError(f"No HTML tables found on {url}")

  df = tables[0].copy()
  df.columns = [str(c).replace("↕", "").strip() for c in df.columns]

  station_col = next(
      (c for c in df.columns if "station" in c.lower()), df.columns[0]
  )
  aqi_col = next((c for c in df.columns if "aqi" in c.lower()), None)
  if aqi_col is None:
    raise ValueError(f"Could not find AQI column in columns: {list(df.columns)}")

  out = pd.DataFrame({
      "station_key": df[station_col].astype(str).str.strip().str.lower(),
      "aqi": pd.to_numeric(df[aqi_col], errors="coerce"),
  }).dropna(subset=["aqi"])
  return out


def fetch_ward_temperatures(
    lats: np.ndarray, lons: np.ndarray, batch_size: int = 50
) -> np.ndarray:
  """Fetch current temperature_2m (°C) from Open-Meteo in batches."""
  temps = np.full(len(lats), np.nan, dtype=float)

  for start in range(0, len(lats), batch_size):
    end = min(start + batch_size, len(lats))
    batch_lats = lats[start:end]
    batch_lons = lons[start:end]

    params = {
        "latitude": ",".join(f"{x:.4f}" for x in batch_lats),
        "longitude": ",".join(f"{y:.4f}" for y in batch_lons),
        "current": "temperature_2m",
        "timezone": "Asia/Kolkata",
    }
    resp = requests.get(OPEN_METEO_URL, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    if isinstance(data, list):
      for i, item in enumerate(data):
        temps[start + i] = item.get("current", {}).get("temperature_2m", np.nan)
    else:
      val = data.get("current", {}).get("temperature_2m", np.nan)
      temps[start:end] = val

  return temps


def main():
  for p in [GEOJSON_PATH, COORDS_CSV, POP_CSV]:
    if not p.exists():
      raise FileNotFoundError(f"Missing required file: {p}")

  pop_df = pd.read_csv(POP_CSV)
  pop_df["ward_no_int"] = pd.to_numeric(
      pop_df["Ward No."], errors="coerce"
  ).astype("Int64")
  pop_df["ward_name_key"] = (
      pop_df["Ward Name"].astype(str).str.strip().str.upper()
  )

  if ZONES_CSV.exists():
    zones_df = pd.read_csv(ZONES_CSV)
    zones_df["ward_no_int"] = pd.to_numeric(
        zones_df["Ward No"], errors="coerce"
    ).astype("Int64")
    pop_df = pop_df.merge(
        zones_df[["ward_no_int", "Zone Name"]].drop_duplicates("ward_no_int"),
        on="ward_no_int",
        how="left",
    )

  gdf_wards = gpd.read_file(GEOJSON_PATH)
  if gdf_wards.crs is None:
    gdf_wards = gdf_wards.set_crs("EPSG:4326")
  gdf_wards_wgs84 = gdf_wards.to_crs("EPSG:4326").copy()

  # Match GeoJSON polygons to the 250 wards in Ward No.,Ward Name,Total Population.csv
  id_col = detect_ward_id_col(gdf_wards_wgs84)
  name_col = detect_ward_name_col(gdf_wards_wgs84)

  if id_col is not None:
    gdf_wards_wgs84["ward_no_int"] = pd.to_numeric(
        gdf_wards_wgs84[id_col], errors="coerce"
    ).astype("Int64")
    gdf_wards_wgs84 = gdf_wards_wgs84.merge(
        pop_df, on="ward_no_int", how="inner"
    )
  elif name_col is not None:
    gdf_wards_wgs84["ward_name_key"] = (
        gdf_wards_wgs84[name_col].astype(str).str.strip().str.upper()
    )
    gdf_wards_wgs84 = gdf_wards_wgs84.merge(
        pop_df, on="ward_name_key", how="inner"
    )
  else:
    raise ValueError(
        f"Could not find a ward ID or ward name column in GeoJSON columns: {list(gdf_wards_wgs84.columns)}"
    )

  # Keep one geometry per ward if split polygons exist, then sort 1..250
  gdf_wards_wgs84 = gdf_wards_wgs84.dissolve(
      by="ward_no_int", as_index=False
  ).sort_values("ward_no_int", ascending=True)
  gdf_wards_wgs84 = gdf_wards_wgs84.merge(
      pop_df.drop(columns=["ward_no_int"]),
      on="ward_name_key",
      how="left",
      suffixes=("", "_dup"),
  )
  gdf_wards_wgs84 = gdf_wards_wgs84.loc[
      :, ~gdf_wards_wgs84.columns.str.endswith("_dup")
  ].reset_index(drop=True)

  gdf_wards_utm = gdf_wards_wgs84.to_crs("EPSG:32643")

  coords_df = pd.read_csv(COORDS_CSV).dropna(subset=["lat", "lon"]).copy()
  coords_df["station_key"] = (
      coords_df["Station"].astype(str).str.strip().str.lower()
  )

  live_aqi = get_live_station_aqi(STATIONS_URL)
  merged_stations = coords_df.merge(live_aqi, on="station_key", how="inner")
  if len(merged_stations) < 3:
    unmatched_live = sorted(
        set(live_aqi["station_key"]) - set(coords_df["station_key"])
    )
    raise RuntimeError(
        f"Only {len(merged_stations)} stations matched with live AQI. "
        f"Sample unmatched station names from portal: {unmatched_live[:10]}"
    )

  gdf_stations_utm = gpd.GeoDataFrame(
      merged_stations,
      geometry=[
          Point(xy)
          for xy in zip(merged_stations["lon"], merged_stations["lat"])
      ],
      crs="EPSG:4326",
  ).to_crs("EPSG:32643")

  rep_points_utm = gdf_wards_utm.geometry.representative_point()
  rep_points_wgs84 = gpd.GeoSeries(rep_points_utm, crs="EPSG:32643").to_crs(
      "EPSG:4326"
  )

  station_xy = np.column_stack(
      [gdf_stations_utm.geometry.x, gdf_stations_utm.geometry.y]
  )
  ward_xy = np.column_stack([rep_points_utm.x, rep_points_utm.y])
  aqi_vals = merged_stations["aqi"].to_numpy(dtype=float)

  tree = cKDTree(station_xy)
  k = min(6, len(merged_stations))
  dists, idxs = tree.query(ward_xy, k=k)
  dists = np.maximum(np.atleast_2d(dists), 1.0)
  idxs = np.atleast_2d(idxs)

  weights = 1.0 / (dists**2)
  interp_aqi = np.round(
      np.sum(weights * aqi_vals[idxs], axis=1) / np.sum(weights, axis=1)
  ).astype(int)

  temps_c = fetch_ward_temperatures(
      rep_points_wgs84.y.to_numpy(), rep_points_wgs84.x.to_numpy()
  )

  gdf_wards_wgs84["interpolated_aqi"] = interp_aqi
  gdf_wards_wgs84["temp_c"] = temps_c

  export_cols = [
      c
      for c in [
          "Ward No.",
          "Ward Name",
          "Zone Name",
          "Total Population",
          "Total SC Population",
          "interpolated_aqi",
          "temp_c",
      ]
      if c in gdf_wards_wgs84.columns
  ]

  csv_out = OUT_DIR / "wards_aqi_temp.csv"
  geojson_out = OUT_DIR / "wards_aqi_temp.geojson"

  gdf_wards_wgs84[export_cols].to_csv(csv_out, index=False)
  gdf_wards_wgs84[export_cols + ["geometry"]].to_file(
      geojson_out, driver="GeoJSON"
  )

  print(
      f"Done. Exported {len(gdf_wards_wgs84)} wards in Ward No. order using"
      f" {len(merged_stations)} matched stations."
  )
  print(f"CSV:     {csv_out}")
  print(f"GeoJSON: {geojson_out}")


if __name__ == "__main__":
  main()