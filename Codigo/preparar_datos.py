"""Prepara copias locales de registros archivados sin reemplazar datos distintos."""
import argparse
import hashlib
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CAPTURA = 'adc_continuo_20261130_111308_163598'
SUFIJOS = ('.csv', '.json', '_etiquetas.csv', '_svm_v4_live.csv')


def sha256(path):
    with path.open('rb') as archivo:
        return hashlib.file_digest(archivo, 'sha256').hexdigest()


def preparar(origen, destino, todos=False):
    origen, destino = Path(origen), Path(destino)
    archivos = sorted(p for p in origen.iterdir() if p.is_file()) if todos else [origen / (CAPTURA + s) for s in SUFIJOS]
    faltan = [p.name for p in archivos if not p.is_file()]
    if faltan:
        raise FileNotFoundError('Faltan archivos de la captura: ' + ', '.join(faltan))
    if not archivos:
        raise ValueError('La carpeta de origen no contiene archivos.')
    if origen.resolve() == destino.resolve():
        raise ValueError('Origen y destino deben ser carpetas distintas.')
    # Comprobar conflictos antes de iniciar la copia.
    for path in archivos:
        objetivo = destino / path.name
        if objetivo.exists() and sha256(path) != sha256(objetivo):
            raise FileExistsError('Existe un archivo distinto; se conserva: ' + str(objetivo))
    destino.mkdir(parents=True, exist_ok=True)
    copiados = 0
    for path in archivos:
        objetivo = destino / path.name
        if objetivo.exists():
            continue
        # xb evita reemplazar un archivo que aparezca durante la operación.
        with path.open('rb') as entrada, objetivo.open('xb') as salida:
            shutil.copyfileobj(entrada, salida)
        if sha256(path) != sha256(objetivo):
            raise OSError('La copia no coincide con el original: ' + str(objetivo))
        copiados += 1
    return len(archivos), copiados


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--todos', action='store_true', help='Preparar todas las mediciones; requiere aproximadamente 1,5 GiB adicionales.')
    parser.add_argument('--origen', type=Path, default=ROOT / 'Datos y mediciones de prueba')
    parser.add_argument('--destino', type=Path, default=ROOT / 'Registros_Protoboard')
    args = parser.parse_args()
    total, nuevos = preparar(args.origen, args.destino, args.todos)
    print(f'{total} archivos comprobados; {nuevos} copiados. Originales conservados.')
    print('Carpeta de trabajo:', args.destino)


if __name__ == '__main__':
    main()
