"""
gen_importer_qgis.py
=====================
Converts .gen polyline files to Shapefile or GeoPackage and loads
them into QGIS. Works in two modes:

  MODE 1 – QGIS Processing Toolbox (recommended for shared use)
  ---------------------------------------------------------------
  Copy this file to the QGIS user scripts folder:

    Windows : C:/Users/<you>/AppData/Roaming/QGIS/QGIS3/profiles/default/processing/scripts/
    Linux   : ~/.local/share/QGIS/QGIS3/profiles/default/processing/scripts/
    macOS   : ~/Library/Application Support/QGIS/QGIS3/profiles/default/processing/scripts/

  Then in QGIS: Processing Toolbox → Scripts → gen_importer_qgis
  (Refresh the toolbox with the green refresh button if it doesn't appear.)

  MODE 2 – QGIS Python Console (quick, no copy needed)
  ---------------------------------------------------------------
  Plugins → Python Console → Show Editor → open this file → ▶ Run

ZERO EXTERNAL DEPENDENCIES
  Uses only modules bundled with every standard QGIS installation:
    - qgis.core  (QgsVectorFileWriter, QgsCoordinateReferenceSystem, …)
    - qgis.PyQt  (Qt dialog widgets)
  No pip install needed on colleagues' machines.

Author: HG Nord GIS workflows
"""

import re
import os
from pathlib import Path

# --- QGIS Processing imports (for Toolbox mode) ---
from qgis.core import (
    QgsProcessingAlgorithm,
    QgsProcessingParameterFile,
    QgsProcessingParameterCrs,
    QgsProcessingParameterEnum,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterFolderDestination,
    QgsProcessingException,
    QgsVectorLayer,
    QgsVectorFileWriter,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsField,
    QgsFields,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant

# --- Qt dialog imports (for Console/Dialog mode) ---
from qgis.PyQt.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QFileDialog, QCheckBox, QMessageBox,
    QGroupBox, QComboBox, QProgressBar, QApplication,
)


# ===========================================================================
# CORE PARSER  (shared by both modes, no external dependencies)
# ===========================================================================

def parse_gen(filepath: str) -> list:
    """
    Parse a .gen file and return a list of feature dicts:
        [{"fid": int, "id": int, "coordinates": [(x, y), ...]}, ...]

    Format:
        <integer_id>
        x1, y1
        x2, y2
        ...
        END
        <integer_id>
        ...
        END
        END        ← file terminator
    """
    features    = []
    current_id  = None
    current_pts = []
    fid         = 0

    id_re    = re.compile(r"^-?\d+$")
    coord_re = re.compile(r"^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$")

    with open(filepath, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue

            if line.upper() == "END":
                if current_pts:
                    features.append({
                        "fid": fid, "id": current_id,
                        "coordinates": current_pts,
                    })
                    fid += 1
                current_pts = []
                current_id  = None

            elif id_re.match(line):
                if current_pts:               # safety: save any open block
                    features.append({
                        "fid": fid, "id": current_id,
                        "coordinates": current_pts,
                    })
                    fid += 1
                    current_pts = []
                current_id = int(line)

            else:
                m = coord_re.match(line)
                if m:
                    current_pts.append((float(m.group(1)), float(m.group(2))))

    return features


# ===========================================================================
# QGIS LAYER BUILDER  (in-memory layer, no file written)
# ===========================================================================

def build_memory_layer(features: list, name: str, crs: QgsCoordinateReferenceSystem):
    """Build an in-memory QgsVectorLayer from parsed features."""
    uri   = f"LineString?crs={crs.authid()}&index=yes"
    layer = QgsVectorLayer(uri, name, "memory")
    if not layer.isValid():
        raise RuntimeError(f"Could not create memory layer with CRS: {crs.authid()}")

    # Add fields
    dp = layer.dataProvider()
    dp.addAttributes([
        QgsField("fid",     QVariant.Int),
        QgsField("well_id", QVariant.Int),
        QgsField("n_pts",   QVariant.Int),
    ])
    layer.updateFields()

    # Add features
    qfeatures = []
    for feat in features:
        pts  = [QgsPointXY(x, y) for x, y in feat["coordinates"]]
        geom = QgsGeometry.fromPolylineXY(pts)
        qf   = QgsFeature()
        qf.setGeometry(geom)
        qf.setAttributes([feat["fid"], feat["id"], len(feat["coordinates"])])
        qfeatures.append(qf)

    dp.addFeatures(qfeatures)
    layer.updateExtents()
    return layer


# ===========================================================================
# FILE WRITER  (Shapefile or GeoPackage via QgsVectorFileWriter — no pip deps)
# ===========================================================================

def write_layer_to_file(layer: QgsVectorLayer, output_path: str,
                        driver: str = "GPKG") -> str:
    """
    Save a QgsVectorLayer to disk using QGIS native writer.

    Parameters
    ----------
    layer       : QgsVectorLayer (memory layer from build_memory_layer)
    output_path : full file path including extension (.shp or .gpkg)
    driver      : 'GPKG' for GeoPackage (default), 'ESRI Shapefile' for .shp

    Returns the output path on success, raises RuntimeError on failure.

    Notes
    -----
    - QGIS writes the .prj as WKT1_ESRI automatically for Shapefiles.
    - QGIS stores the CRS natively for GeoPackage — no extra sidecar files.
    - No external packages required (QgsVectorFileWriter is part of QGIS core).
    """
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName    = driver
    options.fileEncoding  = "UTF-8"

    error, msg, _, _ = QgsVectorFileWriter.writeAsVectorFormatV3(
        layer,
        output_path,
        QgsCoordinateTransformContext(),
        options,
    )

    if error != QgsVectorFileWriter.NoError:
        raise RuntimeError(
            f"QgsVectorFileWriter failed (error {error}): {msg}"
        )

    return output_path


# ===========================================================================
# MODE 1 — QGIS PROCESSING ALGORITHM  (appears in Processing Toolbox)
# ===========================================================================

class GenImporterAlgorithm(QgsProcessingAlgorithm):
    """
    QGIS Processing algorithm — appears in Toolbox under Scripts.
    All parameters are exposed as proper Toolbox widgets (file picker,
    CRS selector, format dropdown, etc.).
    """

    INPUT      = "INPUT"
    CRS        = "CRS"
    FORMAT     = "FORMAT"
    OUTPUT_DIR = "OUTPUT_DIR"
    LOAD       = "LOAD"

    FORMATS = ["GeoPackage (.gpkg)  [recommended]", "Shapefile (.shp)"]

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFile(
            self.INPUT, "Input .gen file",
            behavior=QgsProcessingParameterFile.File,
            fileFilter="GEN files (*.gen);;All files (*)",
        ))
        self.addParameter(QgsProcessingParameterCrs(
            self.CRS, "Coordinate Reference System",
            defaultValue="EPSG:5650",
        ))
        self.addParameter(QgsProcessingParameterEnum(
            self.FORMAT, "Output format",
            options=self.FORMATS,
            defaultValue=0,
        ))
        self.addParameter(QgsProcessingParameterFolderDestination(
            self.OUTPUT_DIR, "Output folder",
        ))
        self.addParameter(QgsProcessingParameterBoolean(
            self.LOAD, "Load result into QGIS after export",
            defaultValue=True,
        ))

    def processAlgorithm(self, parameters, context, feedback):
        gen_path   = self.parameterAsFile(parameters, self.INPUT, context)
        crs        = self.parameterAsCrs(parameters, self.CRS, context)
        fmt_idx    = self.parameterAsEnum(parameters, self.FORMAT, context)
        out_dir    = self.parameterAsString(parameters, self.OUTPUT_DIR, context)
        load_layer = self.parameterAsBoolean(parameters, self.LOAD, context)

        use_gpkg = (fmt_idx == 0)
        driver   = "GPKG" if use_gpkg else "ESRI Shapefile"
        ext      = ".gpkg" if use_gpkg else ".shp"
        stem     = Path(gen_path).stem

        feedback.setProgressText(f"Parsing {gen_path} …")
        features = parse_gen(gen_path)
        feedback.pushInfo(f"Found {len(features)} polyline features")

        if feedback.isCanceled():
            return {}

        feedback.setProgressText("Building layer …")
        layer = build_memory_layer(features, stem, crs)

        out_path = os.path.join(out_dir, stem + ext)
        feedback.setProgressText(f"Writing {driver} → {out_path} …")
        write_layer_to_file(layer, out_path, driver=driver)
        feedback.pushInfo(f"Written: {out_path}")

        if load_layer:
            if use_gpkg:
                load_path = f"{out_path}|layername={stem}"
            else:
                load_path = out_path
            result_layer = QgsVectorLayer(load_path, stem, "ogr")
            if result_layer.isValid():
                QgsProject.instance().addMapLayer(result_layer)
                feedback.pushInfo("Layer loaded into QGIS project.")
            else:
                feedback.pushWarning("Layer written but could not be loaded automatically.")

        return {"OUTPUT": out_path}

    # --- Required metadata ---
    def name(self):        return "gen_importer"
    def displayName(self): return "Import .gen polyline file"
    def group(self):       return "HG Nord tools"
    def groupId(self):     return "hgnord"
    def shortHelpString(self):
        return (
            "Converts ArcInfo/FEFLOW .gen polyline files to Shapefile or GeoPackage.\n\n"
            "The .gen format stores polylines as plain text: an integer ID, "
            "x,y coordinate pairs, and END markers.\n\n"
            "No external Python packages required — uses only QGIS built-in modules."
        )
    def createInstance(self):
        return GenImporterAlgorithm()


# ===========================================================================
# MODE 2 — SIMPLE DIALOG (for Python Console use)
# ===========================================================================

class GenImporterDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import .gen Polyline File  –  HG Nord")
        self.setMinimumWidth(560)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)

        # --- Input ---
        grp_in = QGroupBox("Input")
        lay_in = QVBoxLayout(grp_in)
        row = QHBoxLayout()
        row.addWidget(QLabel(".gen file:"))
        self.le_input = QLineEdit()
        self.le_input.setPlaceholderText("Select input .gen file …")
        row.addWidget(self.le_input)
        btn = QPushButton("Browse")
        btn.clicked.connect(self._browse_input)
        row.addWidget(btn)
        lay_in.addLayout(row)
        layout.addWidget(grp_in)

        # --- CRS ---
        grp_crs = QGroupBox("Coordinate Reference System")
        lay_crs = QVBoxLayout(grp_crs)
        row_crs = QHBoxLayout()
        row_crs.addWidget(QLabel("EPSG:"))
        self.le_crs = QLineEdit("5650")
        self.le_crs.setFixedWidth(80)
        self.le_crs.setToolTip("Enter EPSG integer, e.g. 5650")
        row_crs.addWidget(self.le_crs)
        self.cb_preset = QComboBox()
        self.cb_preset.addItems([
            "5650 – ETRS89/UTM 33N zE-N  (FEFLOW/MV models)",
            "25833 – ETRS89/UTM 33N",
            "25832 – ETRS89/UTM 32N",
            "31469 – DHDN/GK zone 5  (legacy DDR)",
            "4326  – WGS 84 geographic",
        ])
        self.cb_preset.currentIndexChanged.connect(
            lambda i: self.le_crs.setText(
                ["5650","25833","25832","31469","4326"][i]
            )
        )
        row_crs.addWidget(self.cb_preset)
        lay_crs.addLayout(row_crs)
        layout.addWidget(grp_crs)

        # --- Output ---
        grp_out = QGroupBox("Output")
        lay_out = QVBoxLayout(grp_out)
        self.chk_memory = QCheckBox("Load as temporary memory layer (no file written)")
        self.chk_memory.setChecked(True)
        lay_out.addWidget(self.chk_memory)
        self.chk_gpkg = QCheckBox("Save as GeoPackage (.gpkg)  ← recommended")
        lay_out.addWidget(self.chk_gpkg)
        self.chk_shp  = QCheckBox("Save as Shapefile (.shp)")
        lay_out.addWidget(self.chk_shp)
        row_out = QHBoxLayout()
        row_out.addWidget(QLabel("Output folder:"))
        self.le_out = QLineEdit()
        self.le_out.setPlaceholderText("(required when saving files)")
        row_out.addWidget(self.le_out)
        btn_out = QPushButton("Browse")
        btn_out.clicked.connect(self._browse_output)
        row_out.addWidget(btn_out)
        lay_out.addLayout(row_out)
        layout.addWidget(grp_out)

        note = QLabel(
            "ℹ  No external packages needed — uses QGIS built-in modules only."
        )
        note.setStyleSheet("color: gray; font-size: 10px;")
        layout.addWidget(note)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        btn_row = QHBoxLayout()
        self.btn_ok = QPushButton("Import")
        self.btn_ok.setDefault(True)
        self.btn_ok.clicked.connect(self._run)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addStretch()
        btn_row.addWidget(self.btn_ok)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    def _browse_input(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open .gen file", "", "GEN files (*.gen);;All files (*)"
        )
        if path:
            self.le_input.setText(path)
            if not self.le_out.text():
                self.le_out.setText(str(Path(path).parent))

    def _browse_output(self):
        folder = QFileDialog.getExistingDirectory(self, "Select output folder")
        if folder:
            self.le_out.setText(folder)

    def _run(self):
        gen_path = self.le_input.text().strip()
        out_dir  = self.le_out.text().strip()
        try:
            epsg = int(self.le_crs.text().strip())
        except ValueError:
            QMessageBox.warning(self, "Error", "Enter a valid EPSG integer (e.g. 5650).")
            return

        if not gen_path or not os.path.isfile(gen_path):
            QMessageBox.warning(self, "Error", "Please select a valid .gen file.")
            return
        if (self.chk_gpkg.isChecked() or self.chk_shp.isChecked()) and not out_dir:
            QMessageBox.warning(self, "Error", "Please specify an output folder.")
            return

        self.btn_ok.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        QApplication.processEvents()

        try:
            features = parse_gen(gen_path)
            stem     = Path(gen_path).stem
            crs      = QgsCoordinateReferenceSystem(f"EPSG:{epsg}")

            layer = build_memory_layer(features, stem, crs)

            if self.chk_memory.isChecked():
                QgsProject.instance().addMapLayer(layer)

            if self.chk_gpkg.isChecked():
                out_path = os.path.join(out_dir, stem + ".gpkg")
                write_layer_to_file(layer, out_path, driver="GPKG")
                if not self.chk_memory.isChecked():
                    gl = QgsVectorLayer(
                        f"{out_path}|layername={stem}", stem, "ogr"
                    )
                    if gl.isValid():
                        QgsProject.instance().addMapLayer(gl)

            if self.chk_shp.isChecked():
                out_path = os.path.join(out_dir, stem + ".shp")
                write_layer_to_file(layer, out_path, driver="ESRI Shapefile")
                if not self.chk_memory.isChecked() and not self.chk_gpkg.isChecked():
                    sl = QgsVectorLayer(out_path, stem, "ogr")
                    if sl.isValid():
                        QgsProject.instance().addMapLayer(sl)

            self.progress.setRange(0, 1)
            self.progress.setValue(1)
            QMessageBox.information(
                self, "Done",
                f"✓  {len(features)} polyline features imported\n"
                f"   Layer : {stem}\n"
                f"   CRS   : EPSG:{epsg}",
            )
            self.accept()

        except Exception as exc:
            QMessageBox.critical(self, "Import error", str(exc))
            self.progress.setVisible(False)
            self.btn_ok.setEnabled(True)


# ===========================================================================
# ENTRY POINTS
# ===========================================================================

def run_gen_importer():
    """Call from QGIS Python Console to open the dialog."""
    dlg = GenImporterDialog(iface.mainWindow())
    dlg.exec_()


# Auto-run when executed via Python Console "Run script" button
if __name__ == "__main__":
    run_gen_importer()
else:
    try:
        run_gen_importer()
    except NameError:
        pass  # Running as Processing algorithm — dialog not needed
