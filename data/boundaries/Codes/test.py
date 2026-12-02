from pathlib import Path
import geopandas as gpd

BASE_DIR = Path(__file__).resolve().parent
RAW_DIR = BASE_DIR.parent / "raw"

wards = gpd.read_file(RAW_DIR / "Delhi_Wards.geojson")
print(list(wards.columns))
print(wards.head(2))