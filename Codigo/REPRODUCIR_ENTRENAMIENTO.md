# Reproducir el entrenamiento V4

Este procedimiento entrena V4 con las características V3 archivadas y reproduce la selección histórica de capturas. No requiere conectar la placa ni el banco. Para ejecutar el panel habitual se conserva el modelo final ya entregado.

## Archivos incorporados

Todos están en `Validacion_10_pruebas/`, dentro de `Codigo`:

| Archivo | Función |
| --- | --- |
| `svm_v3_offline.joblib` | Modelo V3 original; el entrenamiento V4 registra su huella de integridad. |
| `evaluacion_svm_v3.json` | Características, ventanas y sesiones de desarrollo V3. |
| `pruebas_svm_v3_fijo.json` | Selección de las dos pruebas V3 que formaron parte del desarrollo original V4. |
| `pruebas_svm_v3_fijo_completo_archivado.json` | Registro completo recuperado, conservado sin modificar, que contiene además dos capturas posteriores. |
| `intervalos_confirmados.json` | Registro histórico de intervalos; se conserva como documentación, aunque el entrenamiento V4 desde características no lo lee directamente. |
| `trazabilidad_reproduccion_v4.json` | Procedencia, selección, huellas SHA-256 y resultado de la comprobación. |

El registro completo de pruebas creció después de crear V4. Por eso no se utiliza íntegramente para reproducir aquel entrenamiento: introduciría datos posteriores. El archivo `pruebas_svm_v3_fijo.json` es una selección preparada para esta entrega a partir del registro completo, siguiendo `capturas_fuente` de `evaluacion_svm_v4.json`. Se conservan intactos los valores de sus dos entradas; no se presenta esta selección como una copia literal del archivo histórico original.

## Ejecutar sin reemplazar el modelo final

1. Instalar Python 3.12 y las dependencias mediante las instrucciones del README principal. Debe existir `Codigo/.venv`.
2. Abrir PowerShell dentro de `Codigo`.
3. Ejecutar estos comandos. Crean una carpeta temporal única y copian solamente los programas y los archivos de validación; no duplican todas las mediciones:

```powershell
$replica = Join-Path $env:TEMP ('cavitacion-v4-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $replica | Out-Null
Copy-Item -LiteralPath '.\scripts' -Destination (Join-Path $replica 'scripts') -Recurse
Copy-Item -LiteralPath '.\Validacion_10_pruebas' -Destination (Join-Path $replica 'Validacion_10_pruebas') -Recurse
& '.\.venv\Scripts\python.exe' (Join-Path $replica 'scripts\entrenar_svm_v4.py')
Write-Output ('Resultados en: ' + $replica)
```

El script genera `svm_v4_offline.joblib` y `evaluacion_svm_v4.json` dentro de la carpeta temporal mostrada. Los archivos originales del repositorio permanecen intactos. No ejecutar el entrenamiento directamente en la entrega original, porque reemplaza esos dos archivos.

## Resultado comprobado

La ejecución del 17 de diciembre de 2026, en Python 3.12 con scikit-learn 1.8.0, reprodujo el JSON de evaluación original y un modelo con esta misma huella SHA-256:

```text
b6319d4b277a3d4b1edf5c47b1dde70f687d1fc6764884e10fb625183e43d918
```

En PowerShell se puede comprobar el modelo generado, conservando la variable `$replica` del paso anterior:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $replica 'Validacion_10_pruebas\svm_v4_offline.joblib')
```

El resumen de desarrollo de la estrategia seleccionada es VN = 52, FP = 4, FN = 1 y VP = 27: 84 intervalos evaluables y 94,05 % de exactitud. No confundirlo con el resultado de 95,7 % de una captura en vivo, que corresponde a otra evaluación.

Una versión distinta de las bibliotecas puede cambiar la serialización o los resultados; conservar el entorno documentado y comparar también la evaluación.

## Alcance

Se reproduce el entrenamiento **V4 desde las características V3 conservadas**. No se ha comprobado aquí la reconstrucción completa de V1, V2 y V3 desde CSV; esos scripts históricos tienen otros requisitos y pueden incorporar capturas añadidas posteriormente. Repetir el entrenamiento con los mismos datos tampoco constituye una validación independiente ni una nueva confirmación hidráulica de cavitación.
