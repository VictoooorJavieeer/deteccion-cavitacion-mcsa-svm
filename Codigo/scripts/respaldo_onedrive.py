"""Copia registros cerrados a OneDrive y conserva los originales locales."""
import hashlib
from pathlib import Path
import shutil

CARPETA_ONEDRIVE = Path.home() / 'OneDrive' / 'Tesis_Cavitacion' / 'Registros'


def huella(ruta):
    with ruta.open('rb') as archivo:
        return hashlib.file_digest(archivo, 'sha256').hexdigest()


def respaldar(archivos, destino=CARPETA_ONEDRIVE):
    # OneDrive se encarga de subir estas copias; aqui no se verifica la nube.
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    copias = []
    for origen in map(Path, archivos):
        objetivo = destino / origen.name
        if objetivo.exists():
            if huella(origen) != huella(objetivo):
                raise FileExistsError(f'Ya existe un archivo distinto: {objetivo}')
            copias.append(objetivo)
            continue
        # No sobrescribe archivos existentes. Solo borra una copia propia
        # incompleta si hubo un fallo durante la escritura o verificacion.
        with objetivo.open('xb') as salida:
            try:
                with origen.open('rb') as entrada:
                    shutil.copyfileobj(entrada, salida)
            except Exception:
                salida.close()
                objetivo.unlink()
                raise
        if huella(origen) != huella(objetivo):
            objetivo.unlink()
            raise OSError(f'La copia no coincide con el original: {origen}')
        copias.append(objetivo)
    return copias
