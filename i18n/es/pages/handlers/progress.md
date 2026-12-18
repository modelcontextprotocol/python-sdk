---
translation:
  sections: [5315262fe26b33e1, 9d8e98840f1b78f0, 14771456553b8b84, 8534d8dbb4053a70, 2e9aff14d3a882c0]
  tool: 1
---
# Progreso {#progress}

Una herramienta que tarda treinta segundos y no dice nada durante treinta segundos parece rota.

Las **notificaciones de progreso** lo solucionan. La herramienta informa de cuánto lleva avanzado; el cliente decide qué dibujar con eso: una barra, un indicador giratorio, una línea de log.

## Repórtalo desde la herramienta {#report-it-from-the-tool}

Acepta un parámetro **`Context`** y llama a `report_progress`:

```python title="server.py" hl_lines="8 11"
--8<-- "docs_src/progress/tutorial001.py"
```

Tres argumentos, y tú decides qué significan:

* `progress`: cuánto llevas avanzado. La especificación exige que **aumente** con cada reporte; nunca repitas un valor ni retrocedas.
* `total`: cuánto hay en total, si lo sabes. Opcional.
* `message`: una línea legible para humanos sobre *este* paso. Opcional.

`ctx` se inyecta por su anotación de tipo y el modelo nunca lo ve: el esquema de entrada de `import_catalog` tiene una sola propiedad, `urls`. La página **[El Context](context.md)** trata por completo de ese objeto; el progreso es una de las cosas que te da.

## Escúchalo desde el cliente {#listen-for-it-from-the-client}

El cliente lo activa **por llamada**, pasando `progress_callback=` a `call_tool`:

```python title="client.py" hl_lines="5 14"
import anyio
from mcp import Client


async def show(progress: float, total: float | None, message: str | None) -> None:
    print(f"{message} ({progress}/{total})")


async def main() -> None:
    async with Client("http://localhost:8000/mcp") as client:
        result = await client.call_tool(
            "import_catalog",
            {"urls": ["https://example.com/a.json", "https://example.com/b.json"]},
            progress_callback=show,
        )
    print(result.structured_content)


anyio.run(main)
```

El callback es una función `async` que recibe exactamente lo que reportó el servidor: `progress`, `total`, `message`.

!!! info
    `progress_callback` es el mismo parámetro le pases lo que le pases a `Client`: una URL como aquí, un
    `StdioServerParameters` o el objeto servidor en una prueba. Eso sí, ten en cuenta los tiempos con un
    transporte real. Cada notificación se entrega por su cuenta, al margen de la respuesta, así que los callbacks
    lentos pueden [superponerse](#keep-updates-in-order) y seguir ejecutándose después de que `call_tool` haya devuelto el resultado.
    Solo la conexión de prueba en el mismo proceso ejecuta el callback de forma directa y garantiza que cada reporte llegue antes.

### Pruébalo {#try-it}

Sirve `server.py` por HTTP y luego ejecuta el cliente desde una segunda terminal:

```console
uv run mcp run server.py --transport streamable-http
```

```console
python client.py
```

```text
Imported https://example.com/a.json (1.0/2.0)
Imported https://example.com/b.json (2.0/2.0)
{'result': 'Imported 2 records.'}
```

Cada `await ctx.report_progress(...)` en el servidor se convirtió en una llamada a `show` en el cliente, en orden. El progreso no va empaquetado en el resultado. Se transmite mientras la herramienta sigue trabajando.

!!! warning
    `progress_callback` pertenece a la **llamada**, no al `Client`. No hay un argumento del constructor
    para él, porque llamadas distintas quieren callbacks distintos: una maneja una barra de descarga, la siguiente
    una línea de log.

!!! check
    Ahora borra `progress_callback=show` y ejecútalo de nuevo:

    ```text
    {'result': 'Imported 2 records.'}
    ```

    Ningún error, ningún aviso, el mismo resultado. `report_progress` **no hace nada cuando quien llama no pidió
    progreso**, así que reportas sin condiciones y nunca tienes que preguntarte si alguien está
    escuchando.

### Mantén las actualizaciones en orden {#keep-updates-in-order}

El cliente no espera a que termine un callback para iniciar el siguiente. Si el tuyo espera algo, como una escritura en la base de datos, una actualización más antigua puede terminar en último lugar y sobrescribir otra más reciente.

Usa un bloqueo para ejecutar los callbacks uno por uno:

```python title="client.py" hl_lines="12 15 19"
--8<-- "docs_src/progress/tutorial003.py"
```

* Adquiere el bloqueo antes de esperar cualquier otra cosa en el callback. Así, las actualizaciones se ejecutan en el orden en que llegaron.
* Adquiérelo de nuevo después de `call_tool` para esperar las actualizaciones restantes, de modo que `Done` se guarde al final.

## Cuando no conoces el total {#when-you-dont-know-the-total}

`total` es para cuando conoces el denominador. A menudo no es así: estás vaciando un feed, recorriendo un cursor, descargando algo sin cabecera de longitud.

Omítelo:

```python title="server.py" hl_lines="20"
--8<-- "docs_src/progress/tutorial002.py"
```

El callback recibe `total=None`. Un cliente todavía puede mostrar *actividad* ("3 imported so far...") pero no puede mostrar un porcentaje. No te inventes un total para conseguir una barra más bonita.

!!! tip
    `progress` no tiene por qué contar nada en particular. Bytes, filas, páginas: elige la unidad que el
    usuario reconocería, y promete solo un `total` que puedas cumplir.

## Resumen {#recap}

* `await ctx.report_progress(progress, total=None, message=None)` desde cualquier herramienta que reciba un `Context`.
* El cliente pasa `progress_callback=` a `call_tool`: por llamada, nunca en el `Client`.
* El callback es `async (progress, total, message) -> None` y se dispara mientras la herramienta sigue ejecutándose.
* Si la llamada no lleva callback, `report_progress` no hace nada. Reporta sin condiciones.
* Omite `total` cuando no lo conozcas; el callback recibe `None`.

El progreso es para un cliente que sigue esperando. Lo que ve tu herramienta cuando el cliente deja de esperar es **[Cancelación](cancellation.md)**.
