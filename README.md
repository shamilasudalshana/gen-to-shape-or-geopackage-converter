# gen-to-qgis

Convert ArcInfo/FEFLOW-style `.gen` polyline files into GIS formats (Shapefile, GeoPackage) for use in QGIS and other GIS software.

Developed for hydrogeological groundwater modelling workflows at **HG Nord**, Mecklenburg-Vorpommern, Germany.

---

## What is a `.gen` file?

A `.gen` file is a plain-text polyline format used by modelling tools such as FEFLOW and ArcInfo. Each feature block starts with an integer ID (e.g. a groundwater well number), followed by `x, y` coordinate pairs, and ends with `END`. The file itself ends with a double `END`.

```
6
33291375.0, 5972725.0
33291364.0, 5972720.0
...
END
6
33291225.0, 5972675.0
...
END
END
```

---

## Files

| File | Purpose |
|------|---------|
| `gen_importer_qgis.py` | QGIS script — Processing Toolbox or Python Console |
| `gen_to_shapefile.py` | Standalone command-line converter (no QGIS needed) |

---

## Option A — QGIS Processing Toolbox ✅ Recommended for shared use

This is the easiest option for colleagues. The script appears as a standard tool in the QGIS Processing Toolbox — no programming knowledge needed.

### Step 1 — Copy the script to the QGIS scripts folder

| Platform | Path |
|----------|------|
| **Windows** | `C:\Users\<username>\AppData\Roaming\QGIS\QGIS3\profiles\default\processing\scripts\` |
| **Linux** | `~/.local/share/QGIS/QGIS3/profiles/default/processing/scripts/` |
| **macOS** | `~/Library/Application Support/QGIS/QGIS3/profiles/default/processing/scripts/` |

Copy `gen_importer_qgis.py` into that folder. Create the folder if it does not exist.

### Step 2 — Open the tool in QGIS

1. Open QGIS
2. Go to **Processing → Toolbox** (or press `Ctrl+Alt+T`)
3. Click the **green refresh button** (⟳) at the top of the Toolbox panel
4. Look for **Scripts → HG Nord tools → Import .gen polyline file**
5. Double-click to open — a standard QGIS parameter dialog appears

![Processing Toolbox dialog with file picker, CRS selector and format dropdown]

### Step 3 — Fill in the parameters

| Parameter | What to enter |
|-----------|--------------|
| Input `.gen` file | Browse to your `.gen` file |
| Coordinate Reference System | Enter EPSG code, e.g. `EPSG:5650` — or use the CRS selector button |
| Output format | GeoPackage (recommended) or Shapefile |
| Output folder | Where to save the file |
| Load result into QGIS | ✓ checked by default — layer appears on canvas automatically |

Click **Run**. The layer is written to disk and loaded into the QGIS project.

### No installation required

> **`gen_importer_qgis.py` uses only modules that are already bundled with every standard QGIS installation.** No `pip install` is needed. Colleagues only need QGIS — nothing else.

This works because the script uses `QgsVectorFileWriter` (QGIS built-in) instead of external packages like `pyshp` or `fiona`. QGIS handles CRS, file writing, and `.prj` generation internally.

---

## Option B — QGIS Python Console

Useful for quick one-off conversions or testing without copying files.

1. Open QGIS → **Plugins → Python Console**
2. Click **Show Editor** (script pad icon on the right)
3. Click **Open** and select `gen_importer_qgis.py`
4. Press **▶ Run script**
5. A dialog opens — fill in the file, CRS, and output options, then click **Import**

---

## Option C — Command line (no QGIS needed)

For scripted batch conversion or server environments without QGIS.

```bash
# Install dependencies (only needed for this option)
pip install pyshp pyproj fiona

# Convert to Shapefile only
python gen_to_shapefile.py input.gen ./output --crs EPSG:5650

# Convert to Shapefile + GeoPackage
python gen_to_shapefile.py input.gen ./output --crs EPSG:5650 --gpkg
```

Output files written to `./output/`:

```
input.shp   ← geometry
input.shx   ← spatial index
input.dbf   ← attributes (fid, well_id, n_pts)
input.prj   ← CRS in WKT1_ESRI format (auto-detected by QGIS)
input.gpkg  ← GeoPackage with CRS embedded (optional, --gpkg flag)
```

---

## Choosing a CRS

The EPSG code must match the coordinate system of your model. Common codes used in German hydrogeological practice:

| EPSG | Name | When to use |
|------|------|-------------|
| **5650** | ETRS89 / UTM zone 33N (zE-N) | FEFLOW models in MV — X coordinates start with `332…`–`334…` |
| 25833 | ETRS89 / UTM zone 33N | Standard modern UTM 33N |
| 25832 | ETRS89 / UTM zone 32N | Western Germany |
| 31469 | DHDN / GK zone 5 | Legacy DDR Gauss-Krüger maps |
| 4326 | WGS 84 | Geographic coordinates (degrees) |

> **Tip:** If your X coordinates start with `33` followed by 6 more digits (e.g. `33291375`), you are likely in **EPSG:5650** — the `33` prefix is the UTM zone number embedded in the false easting.

---

## Why GeoPackage instead of GeoJSON?

[RFC 7946](https://datatracker.ietf.org/doc/html/rfc7946) (the GeoJSON standard) **requires all coordinates to be in EPSG:4326 (WGS 84 geographic)**. QGIS enforces this: opening a GeoJSON file with projected coordinates triggers:

```
No transform is available between unnamed and EPSG:4326 - WGS 84.
```

**GeoPackage** (`.gpkg`) stores the CRS natively alongside the geometry — no transform errors, no manual CRS assignment.

---

## Attributes

Each output feature contains three attribute fields:

| Field | Type | Description |
|-------|------|-------------|
| `fid` | Integer | Sequential 0-based feature index |
| `well_id` | Integer | ID integer from the `.gen` header line |
| `n_pts` | Integer | Number of vertices in the polyline |

---

## Dependencies by option

| Option | Requires | Extra install? |
|--------|----------|----------------|
| A — Processing Toolbox | QGIS only | **None** |
| B — Python Console | QGIS only | **None** |
| C — Command line | Python + pip packages | `pip install pyshp pyproj fiona` |

---

## Contributing

Bug reports and pull requests are welcome. Please open an issue first for larger changes.

---

## License

MIT License — see `LICENSE` for details.
