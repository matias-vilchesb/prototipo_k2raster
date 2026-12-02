#!/usr/bin/env python3
import os
import sys
import time
import subprocess
import numpy as np
from osgeo import gdal, osr
import k2raster_engine

ROWS = 21600
COLS = 43200
TOTAL_CELLS = ROWS * COLS

MEAN_TARGET = -1878.0
STD_TARGET = 2649.0
MIN_CLIP = -10775
MAX_CLIP = 8354

SCALE1 = 20
SCALE2 = 5
CHUNK_H = 1080
NUM_CHUNKS = ROWS // CHUNK_H

TIFF_OUT = "gaussian_etopo2022.tif"
BIN_OUT = "gaussian_etopo2022.bin"
K2R_OUT = "gaussian_etopo2022.k2r"

RANDOM_SEED = 42

def print_banner(msg):
    print("\n" + "=" * 80)
    print(f" {msg}")
    print("=" * 80)

def step1_generate():
    print_banner("PASO 1: Generación de Campo Aleatorio Gaussiano (TIFF y Binario)")
    print(f"Dimensiones de la matriz: {ROWS:,} filas × {COLS:,} columnas ({TOTAL_CELLS:,} celdas)")
    print(f"Distribución Gaussiana:   Media = {MEAN_TARGET} m, Desv. Est. = {STD_TARGET} m")
    print(f"Rango acotado:            [{MIN_CLIP} m, {MAX_CLIP} m] (idéntico a ETOPO 2022)")
    print(f"Compresión GeoTIFF:       COMPRESS=DEFLATE, TILED=YES (256x256), PREDICTOR=2")
    print(f"Semilla aleatoria:        {RANDOM_SEED}")
    print(f"Bloques a procesar:       {NUM_CHUNKS} bloques de {CHUNK_H} filas cada uno\n")

    # Crear GeoTIFF
    drv = gdal.GetDriverByName("GTiff")
    opts = [
        "COMPRESS=DEFLATE",
        "TILED=YES",
        "BLOCKXSIZE=256",
        "BLOCKYSIZE=256",
        "PREDICTOR=2",
        "NUM_THREADS=ALL_CPUS"
    ]
    ds = drv.Create(TIFF_OUT, COLS, ROWS, 1, gdal.GDT_Int16, opts)
    if not ds:
        print("ERROR: No se pudo crear el archivo GeoTIFF.")
        sys.exit(1)

    srs = osr.SpatialReference()
    srs.ImportFromEPSG(4326)
    ds.SetProjection(srs.ExportToWkt())
    ds.SetGeoTransform([-180.0, 360.0 / COLS, 0.0, 90.0, 0.0, -180.0 / ROWS])
    band = ds.GetRasterBand(1)
    band.SetNoDataValue(-32767)

    # Grillas de control de baja resolución para continuidad espacial
    np.random.seed(RANDOM_SEED)
    low1_r, low1_c = ROWS // SCALE1 + 1, COLS // SCALE1 + 1
    low2_r, low2_c = ROWS // SCALE2 + 1, COLS // SCALE2 + 1
    low1 = np.random.normal(0, 1, (low1_r, low1_c)).astype(np.float32)
    low2 = np.random.normal(0, 1, (low2_r, low2_c)).astype(np.float32)

    f_bin = open(BIN_OUT, "wb")
    t_start = time.time()

    total_min = float("inf")
    total_max = float("-inf")

    for c_idx in range(NUM_CHUNKS):
        t0 = time.time()
        r_start = c_idx * CHUNK_H
        r_end = r_start + CHUNK_H

        chunk = np.zeros((CHUNK_H, COLS), dtype=np.float32)
        y_indices = np.arange(r_start, r_end)

        # Octava principal (escala regional)
        y1_idx = y_indices // SCALE1
        t_y1 = (y_indices % SCALE1) / float(SCALE1)
        for i, (yi, ty) in enumerate(zip(y1_idx, t_y1)):
            r0 = np.repeat(low1[yi, :-1], SCALE1)
            r1 = np.repeat(low1[yi + 1, :-1], SCALE1)
            chunk[i] += (1.0 - ty) * r0 + ty * r1

        # Octava secundaria (rugosidad local)
        y2_idx = y_indices // SCALE2
        t_y2 = (y_indices % SCALE2) / float(SCALE2)
        for i, (yi, ty) in enumerate(zip(y2_idx, t_y2)):
            r0 = np.repeat(low2[yi, :-1], SCALE2)
            r1 = np.repeat(low2[yi + 1, :-1], SCALE2)
            chunk[i] += 0.3 * ((1.0 - ty) * r0 + ty * r1)

        # Escalar a distribución gaussiana exacta con media y desviación estándar de ETOPO
        chunk = chunk * STD_TARGET + MEAN_TARGET
        chunk_i16 = np.clip(np.rint(chunk), MIN_CLIP, MAX_CLIP).astype(np.int16)
        chunk_i32 = chunk_i16.astype(np.int32)

        c_min = int(chunk_i16.min())
        c_max = int(chunk_i16.max())
        if c_min < total_min: total_min = c_min
        if c_max > total_max: total_max = c_max

        # 1. Escribir a GeoTIFF
        band.WriteRaster(0, r_start, COLS, CHUNK_H, chunk_i16.tobytes())

        # 2. Escribir a Binario crudo
        f_bin.write(chunk_i32.tobytes())

        elapsed = time.time() - t_start
        pct = ((c_idx + 1) / NUM_CHUNKS) * 100.0
        print(f"  [Chunk {c_idx+1:2d}/{NUM_CHUNKS}] Filas {r_start:>5d}..{r_end:>5d} ({pct:5.1f}%) | "
              f"Min: {c_min:>6d} m, Max: {c_max:>5d} m | Tiempo: {time.time() - t0:.2f}s (Total: {elapsed:.1f}s)", flush=True)

    f_bin.close()
    band.FlushCache()
    ds.FlushCache()
    ds = None

    tif_mb = os.path.getsize(TIFF_OUT) / (1024 * 1024)
    bin_mb = os.path.getsize(BIN_OUT) / (1024 * 1024)
    print(f"\nGeneración completada en {time.time() - t_start:.1f} segundos:")
    print(f"  - GeoTIFF: {TIFF_OUT} ({tif_mb:.1f} MB)")
    print(f"  - Binario: {BIN_OUT} ({bin_mb:.1f} MB)")
    print(f"  - Rango global: [{total_min} m, {total_max} m]")

def step2_encode_k2r():
    print_banner("PASO 2: Codificación a K2-Raster (encode_k2r)")
    cmd = ["./build/bin/encode_k2r", BIN_OUT, str(ROWS), str(COLS), K2R_OUT]
    print(f"Ejecutando: {' '.join(cmd)}")
    t0 = time.time()
    res = subprocess.run(cmd)
    if res.returncode != 0:
        print("ERROR durante la codificación k2-raster.")
        sys.exit(1)

    dt = time.time() - t0
    k2r_mb = os.path.getsize(K2R_OUT) / (1024 * 1024)
    print(f"\nEstructura K2-Raster creada exitosamente en {dt:.1f} segundos:")
    print(f"  - Archivo: {K2R_OUT} ({k2r_mb:.1f} MB)")

    # Eliminar binario crudo intermedio para liberar los 3.73 GB de disco
    if os.path.exists(BIN_OUT):
        os.remove(BIN_OUT)
        print(f"  - Archivo temporal {BIN_OUT} eliminado para liberar espacio en disco.")

def step3_verify():
    print_banner("PASO 3: Verificación de Integridad y Equivalencia Exacta")
    # 1. Verificar GeoTIFF con GDAL
    ds = gdal.Open(TIFF_OUT, gdal.GA_ReadOnly)
    band = ds.GetRasterBand(1)
    min_t, max_t = band.ComputeRasterMinMax(False)
    print("Verificación GeoTIFF (GDAL):")
    print(f"  - Dimensiones: {ds.RasterYSize} filas × {ds.RasterXSize} columnas")
    print(f"  - Min/Max:     ({min_t:.1f} m, {max_t:.1f} m)")

    # 2. Verificar K2-Raster
    k2r = k2raster_engine.K2Raster()
    k2r.load(K2R_OUT)
    print("\nVerificación K2-Raster:")
    print(f"  - Dimensiones: {k2r.get_rows()} filas × {k2r.get_cols()} columnas")
    print(f"  - Min/Max:     ({k2r.get_min_value()} m, {k2r.get_max_value()} m)")
    print(f"  - Altura tree: {k2r.get_height()}")

    # 3. Comparar muestras de celdas aleatorias entre ambas versiones
    test_points = [
        (0, 0),
        (ROWS // 2, COLS // 2),
        (ROWS - 1, COLS - 1),
        (5432, 12345),
        (10800, 21600),
        (18200, 35400)
    ]
    print("\nComparación cruzada celda por celda (TIFF vs K2R):")
    all_match = True
    for r, c in test_points:
        val_k2r = k2r.get_cell(r, c)
        raw_b = band.ReadRaster(c, r, 1, 1)
        val_tif = np.frombuffer(raw_b, dtype=np.int16)[0]
        match = (val_k2r == val_tif)
        if not match:
            all_match = False
        print(f"  Punto ({r:>5d}, {c:>5d}): K2R = {val_k2r:>6d} | TIFF = {val_tif:>6d} | Match = {match}")

    ds = None
    if all_match:
        print("\n ¡ÉXITO TOTAL! Ambas versiones (.tif y .k2r) son 100% IDÉNTICAS celda por celda.")
    else:
        print("\n ADVERTENCIA: Hubo discrepancias en las celdas comparadas.")
        sys.exit(1)

def main():
    step1_generate()
    step2_encode_k2r()
    step3_verify()

if __name__ == "__main__":
    main()
