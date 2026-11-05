import sys
import time
import numpy as np

try:
    from osgeo import gdal
except ImportError:
    import gdal

filename = sys.argv[1] if len(sys.argv) > 1 else "/home/ubb/Descargas/ETOPO_2022_v1_30s_N90W180_surface.tif"
output_bin = sys.argv[2] if len(sys.argv) > 2 else "raster.bin"

try:
    print(f"Abriendo raster con GDAL: {filename}...")
    t0 = time.time()
    ds = gdal.Open(filename, gdal.GA_ReadOnly)
    if not ds:
        print(f"Error: No se pudo abrir {filename}")
        sys.exit(1)

    band = ds.GetRasterBand(1)
    filas = ds.RasterYSize
    columnas = ds.RasterXSize
    total_celdas = filas * columnas

    print(f"--- ¡Metadatos detectados en {filename}! ---")
    print(f"Filas: {filas:,}")
    print(f"Columnas: {columnas:,}")
    print(f"Total de celdas: {total_celdas:,}")

    chunk_rows = 2048
    min_val = float("inf")
    max_val = float("-inf")

    with open(output_bin, "wb") as f_out:
        for row_start in range(0, filas, chunk_rows):
            h = min(chunk_rows, filas - row_start)
            dt = band.DataType
            # GDAL data types: 1=Byte, 2=UInt16, 3=Int16, 4=UInt32, 5=Int32, 6=Float32, 7=Float64
            raw_bytes = band.ReadRaster(0, row_start, columnas, h)
            if dt == 3: # Int16
                data = np.frombuffer(raw_bytes, dtype=np.int16)
            elif dt == 2: # UInt16
                data = np.frombuffer(raw_bytes, dtype=np.uint16)
            elif dt == 6: # Float32
                data = np.frombuffer(raw_bytes, dtype=np.float32)
            elif dt == 7: # Float64
                data = np.frombuffer(raw_bytes, dtype=np.float64)
            elif dt == 1: # Byte
                data = np.frombuffer(raw_bytes, dtype=np.uint8)
            elif dt == 5: # Int32
                data = np.frombuffer(raw_bytes, dtype=np.int32)
            else:
                data = np.frombuffer(raw_bytes, dtype=np.int16)

            if np.issubdtype(data.dtype, np.floating):
                data = np.nan_to_num(data, nan=0.0)
                chunk_int = np.rint(data).astype(np.int32)
            else:
                chunk_int = data.astype(np.int32)

            c_min = int(chunk_int.min())
            c_max = int(chunk_int.max())
            if c_min < min_val: min_val = c_min
            if c_max > max_val: max_val = c_max

            f_out.write(chunk_int.tobytes())

            prog = (row_start + h) / filas * 100
            print(f"  Procesando... {prog:5.1f}% ({row_start + h:,}/{filas:,} filas)", end="\r")

    print(f"\nDatos crudos int32 guardados en: {output_bin} ({time.time() - t0:.1f}s)")
    print(f"Cota mínima: {min_val} m, Cota máxima: {max_val} m")

    print("\n--- PASO FINAL ---")
    print("Comando de compresión K2-Raster:")
    print(f"./build/bin/encode_k2r {output_bin} {filas} {columnas} <nombre_salida.k2r>")

except Exception as e:
    print(f"Error procesando raster: {e}")
    sys.exit(1)
