# Visualización de Datos Ráster con Estructuras Compactas ($k^2$-ráster)

Prototipo de visualización interactiva multiescala sobre mapas ráster masivos utilizando la estructura de datos compacta **$k^2$-ráster**, sin necesidad de descomprimir la matriz completa ni almacenar pirámides de imágenes adicionales.

El proyecto extiende la biblioteca base en C++ de $k^2$-ráster con algoritmos de consulta multiescala con freno de profundidad (`get_cell_promedio`) y muestreo adaptativo de ventana (`get_values_sampled`), expuestos a Python mediante `pybind11` (`k2raster_engine`) e integrados en un visor web interactivo (`visor_web.py`).

- **Autores:** José Hormazábal y Matías Vilches
- **Profesora Guía:** Mónica Caniupán | **Profesor Co-Guía:** Rodrigo Torres
- **Institución:** Ingeniería Civil en Informática, Universidad del Bío-Bío


Los mapas nombrados en este README son de ejemplo, no estan en el repositorio, deben descargar y mover a la carpeta del proyecto sus mapas.
De todos modos estos son los sitios en donde se consiguieron conjuntos de datos que se utilizaron.

Mapa ETOPO 2022: https://www.ncei.noaa.gov/products/etopo-global-relief-model (La opción de ice surface elevation geotiff 30 Arc-second)

Mapa GEBCO 2023: https://data-ceda-ac-uk.translate.goog/bodc/gebco/global/gebco_2023/ice_surface_elevation/geotiff?_x_tr_sl=en&_x_tr_tl=es&_x_tr_hl=es&_x_tr_pto=tc (La opción gebco_2023_n90.0_s0.0_w-180.0_e-90.0.tif)

En caso de tener problemas con la descarga asegurarse de tener el traductor automatico desactivado en el sitio web.

Mapa Sintético Gaussiano: A diferencia de los dos anteriores, este conjunto de control no se descarga, sino que se genera localmente mediante el script `generar_mapa_gaussiano.py`. Se construye replicando las mismas dimensiones y parámetros estadísticos de ETOPO 2022, generando por bloques una superficie aleatoria con distribución normal (gaussiana) y continuidad espacial suave. No requiere tener el archivo de ETOPO descargado previamente, pero sí haber compilado antes el proyecto. Para crearlo, ejecuta desde la raíz del repositorio:

```bash
python3 generar_mapa_gaussiano.py
```


---

## Tabla de Contenidos

1. [Requisitos Previos](#1-requisitos-previos)
2. [Compilación del Proyecto](#2-compilación-del-proyecto)
3. [Paso Previo: Convertir un Mapa Ráster (GeoTIFF) a $k^2$-ráster (`.k2r`)](#3-paso-previo-convertir-un-mapa-ráster-geotiff-a-k2-ráster-k2r)
4. [Uso del Visor Web y Apertura de Mapas](#4-uso-del-visor-web-y-apertura-de-mapas)
5. [Estructura Principal del Proyecto](#5-estructura-principal-del-proyecto)
6. [Créditos y Licencia](#6-créditos-y-licencia)

---

## 1. Requisitos Previos

El proyecto está diseñado para ejecutarse en entornos **GNU/Linux** (probado en Ubuntu 22.04 LTS). Requiere herramientas de compilación C++11/14 y Python 3 con `numpy`, `pybind11` y `GDAL` (este último para convertir mapas GeoTIFF).

Para instalar todas las dependencias en Ubuntu/Debian:

```bash
sudo apt update
sudo apt install -y build-essential cmake git python3 python3-dev python3-numpy python3-gdal pybind11-dev
```

---

## 2. Compilación del Proyecto

Si clonas el repositorio desde cero o modificas el código C++ (`include/`, `src/` o `wrapper.cpp`), compila tanto las herramientas de codificación como el motor para Python ejecutando:

```bash
# 1. Inicializar submódulos externos (sdsl-lite, malloc_count)
git submodule update --init --recursive

# 2. Compilar en modo Release (optimización -O3)
mkdir -p build && cd build
cmake -DCMAKE_BUILD_TYPE=Release ..
make -j$(nproc) encode_k2r k2raster_engine
cd ..

# 3. Copiar el módulo compilado de Python a la raíz del proyecto
cp build/lib/k2raster_engine*.so .
```

Al finalizar, tendrás disponibles:
- `./build/bin/encode_k2r`: ejecutable en C++ que construye archivos compactos `.k2r`.
- `./k2raster_engine.cpython-*.so`: módulo nativo importado por `visor_web.py`.

---

## 3. Paso Previo: Convertir un Mapa Ráster (GeoTIFF) a $k^2$-ráster (`.k2r`)

El codificador `encode_k2r` recibe como entrada una matriz binaria secuencial de enteros de 32 bits (`int32`, orden por filas) junto con su cantidad exacta de filas y columnas. Para transformar cualquier mapa ráster estándar en formato **GeoTIFF (`.tif`)** a **`.k2r`**, sigue estos dos pasos:

### Paso 3.1: Extraer el binario `int32` y obtener dimensiones con `preparar_tiff.py`

El script `preparar_tiff.py` lee el archivo `.tif` por bloques mediante GDAL (evitando saturar la memoria RAM en mapas de varios gigabytes), convierte las celdas a enteros de 32 bits y muestra en pantalla las dimensiones exactas del mapa:

```bash
python3 preparar_tiff.py ruta/al/mapa.tif mapa_temporal.bin
```

Al terminar, la consola mostrará las filas, columnas y el comando listo para el paso siguiente, por ejemplo:

```text
--- ¡Metadatos detectados en ruta/al/mapa.tif! ---
Filas: 21,600
Columnas: 43,200
Total de celdas: 933,120,000
...
Datos crudos int32 guardados en: mapa_temporal.bin
--- PASO FINAL ---
Comando de compresión K2-Raster:
./build/bin/encode_k2r mapa_temporal.bin 21600 43200 <nombre_salida.k2r>
```

> **Nota para mapas con decimales:** Si el GeoTIFF original contiene valores en punto flotante (`Float32`/`Float64`), `preparar_tiff.py` reemplaza valores nulos (`NaN`) por `0` y redondea al entero más cercano.

### Paso 3.2: Construir el archivo compacto `.k2r` con `encode_k2r`

Ejecuta `encode_k2r` indicando el archivo `.bin` generado, el número de **filas**, el número de **columnas** (sin puntos ni comas) y el nombre de salida `.k2r`:

```bash
./build/bin/encode_k2r mapa_temporal.bin 21600 43200 mi_mapa.k2r
```

**Opciones adicionales de `encode_k2r`:**
- `-c`: verifica automáticamente al terminar que todas las celdas del `.k2r` coincidan con la matriz original.
- `-k <valor>`: factor de subdivisión $k$ del árbol (por defecto `2`, dividiendo en cuadrantes de $2 \times 2$).

Una vez creado `mi_mapa.k2r`, puedes borrar el archivo binario intermedio para liberar espacio en disco:

```bash
rm mapa_temporal.bin
```

---

## 4. Uso del Visor Web y Apertura de Mapas

### 4.1. Iniciar el servidor con un mapa `.k2r`

Desde la carpeta raíz del proyecto, ejecuta `visor_web.py` pasándole como argumento la ruta del archivo `.k2r` que deseas abrir:

```bash
python3 visor_web.py etopo2022.k2r
```

También puedes abrir cualquier otro mapa convertido (por ejemplo, `gebco2023_nw.k2r`, `gaussian_etopo2022.k2r` o un mapa propio):

```bash
python3 visor_web.py gebco2023_nw.k2r
python3 visor_web.py gaussian_etopo2022.k2r
python3 visor_web.py mi_mapa.k2r
```

*(Si ejecutas `python3 visor_web.py` sin argumentos, cargará por defecto `etopo2022.k2r` o el primer archivo `.k2r` presente en el directorio).*

Cuando el archivo termine de cargarse en memoria RAM, verás en la terminal:

```text
Cargando dataset K2-Raster: etopo2022.k2r...
 Mapa cargado en 381.45 ms: 21600x43200 (933,120,000 celdas) [Árbol K2-Raster: 16 niveles]
================================================================
 Funcionando correctamente
   http://localhost:8081
================================================================
```

### 4.2. Abrir y navegar en el navegador

1. Abre tu navegador web e ingresa a: **`http://localhost:8081`**
2. Interactúa con el mapa mediante los siguientes controles:
   - **Acercar / Alejar (Zoom):** gira la **rueda del ratón** sobre la zona de interés o usa los botones **`+`** y **`−`** en la esquina inferior derecha.
   - **Desplazamiento lateral (Paneo):** mantén presionado el **clic izquierdo** y arrastra el mapa.
   - **Restablecer vista global (`1x`):** haz clic en el botón **`⟲`** (esquina inferior derecha) o haz **doble clic** sobre el lienzo.
   - **Inspección puntual y métricas (HUD superior izquierdo):** al mover el cursor verás en tiempo real:
     - **Tiempo de respuesta (`ms`):** latencia pura de extracción en C++ para la vista actual.
     - **Celda `[fila, columna]` y Valor (`m`):** coordenada matricial exacta bajo el puntero y su valor recuperado directamente desde el $k^2$-ráster.
     - **Celdas de la ventana:** cantidad de celdas del mapa abarcadas en el nivel de acercamiento actual.

### 4.3. Cambiar de mapa o cerrar el visor

Para cerrar el servidor o cargar un mapa distinto:
1. En la terminal donde corre el visor, presiona **`Ctrl + C`**.
2. Ejecuta nuevamente `python3 visor_web.py <nuevo_mapa.k2r>`.
3. Recarga la pestaña del navegador (**`F5`**).

---

## 5. Estructura Principal del Proyecto

| Archivo / Carpeta | Descripción |
| :--- | :--- |
| `include/k2_raster.hpp` | Implementación en C++ de la estructura $k^2$-ráster, incluyendo `get_cell_promedio` y utilidades de nivel/bloque. |
| `wrapper.cpp` | Enlace `pybind11` que expone la clase `K2Raster` y el algoritmo `get_values_sampled` hacia Python (`k2raster_engine`). |
| `visor_web.py` | Servidor HTTP multihilo y cliente web HTML5 Canvas para navegación interactiva sobre archivos `.k2r`. |
| `preparar_tiff.py` | Script GDAL para convertir mapas GeoTIFF (`.tif`) por franjas a binario crudo `int32` antes de codificarlos. |
| `src/k2_raster_encode.cpp` | Código fuente del ejecutable `encode_k2r` para construir archivos `.k2r` optimizando el uso de memoria. |
| `generar_mapa_gaussiano.py` | Generador automatizado del conjunto de datos sintético de control Gaussiano (`.tif` y `.k2r`). |
| `run_unified_benchmark_standard_suite.py` | Suite de evaluación experimental comparativa (20 repeticiones por consulta). |

---

## 6. Créditos y Licencia

Este proyecto se construye sobre la biblioteca libre **`k2-raster`** desarrollada originalmente por **Fernando Silva-Coira** (*Laboratorio de Bases de Datos, Universidade da Coruña*) junto con **`sdsl-lite`** (*Succinct Data Structure Library*), distribuida bajo licencia **GNU LGPL v2.1** (ver archivo `LICENSE`).
