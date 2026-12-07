# Perú Gol

Sistema interno de Gol Perú para que administración y trabajadores gestionen reservas y cobros de las canchas.

| Historia | Funcionalidad |
| --- | --- |
| HU01 · RF07 | Inicio y cierre de sesión, permisos por rol y autoría de las reservas y cambios de configuración. |
| HU02 · RF08 | Alta y edición de canchas, habilitación por cancha y horarios de atención. Inicialmente hay dos canchas y se atiende de martes a domingo de 10:00 a 23:00. |
| HU03 · RF01 | Alta de reservas con cliente, teléfono, cancha, fecha, horas, tipo de uso y canal. |
| HU04 · RF02 | Agendas diaria y semanal, consulta de disponibilidad, aviso de cruce y sugerencias de horarios alternativos. |
| HU05 · RF03 | Tarifa por hora por cancha, estimación en el formulario y cálculo del importe al guardar la reserva. |
| HU06 · RF04 | Abonos en efectivo y Yape, historial por reserva y consulta de importes, saldos y estados. |
| HU07 · RF05 | Consulta de cierre por fecha de cobro, totales por medio, saldos de la jornada y cotejo manual. |
| HU08 · RF06 | Reprogramación, cancelación e inasistencia con motivo e historial, bajo permisos de Administración. |

## Probar en local

Necesitas Python 3.12 o superior y PostgreSQL. Con Docker Compose, levanta la base desde la raíz del repositorio.

```powershell
docker compose up -d --wait
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py demo --ejemplos
.\.venv\Scripts\python.exe manage.py runserver
```

Abre [http://127.0.0.1:8000](http://127.0.0.1:8000). El comando `demo` crea estas cuentas para pruebas locales y `--ejemplos` agrega reservas ficticias.

| Rol | Usuario | Contraseña |
| --- | --- | --- |
| Administración | `administradora_demo` | `GolDemo-Admin26!` |
| Trabajador | `trabajador_demo` | `GolDemo-Trabajo26!` |

En macOS o Linux, usa `python3 -m venv .venv` y `.venv/bin/python` en los comandos. Si ya tienes PostgreSQL, crea una base y ajusta las variables `PGDATABASE`, `PGUSER`, `PGPASSWORD`, `PGHOST` y `PGPORT` antes de migrar. La migración inicial requiere la extensión `btree_gist`. La conexión local predeterminada coincide con `compose.yaml` y usa el puerto `55432`.

En VS Code, abre la carpeta raíz y elige **Terminal → Ejecutar tarea**. Ejecuta las tareas **Perú Gol** en este orden: preparar entorno, instalar dependencias, iniciar PostgreSQL, migrar base de datos, crear demo y ejecutar servidor. Usa una terminal con la configuración de la base local.

### Recorrido para la demo

1. Entra como trabajador. Abre la agenda diaria, selecciona un horario libre y registra una reserva. El detalle muestra quién la creó y cuándo.
2. En la misma cancha, prueba guardar un intervalo que se cruce y otro que empiece exactamente al terminar la primera reserva. Comprueba ambas agendas y revisa la vista semanal en un ancho de celular.
3. Entra como administradora. Cambia un horario o deshabilita una cancha y verifica que el formulario aplique la nueva configuración. Las reservas ya guardadas se conservan y los cambios quedan registrados.

La disponibilidad se consulta desde el formulario y se revalida en el servidor al guardar. PostgreSQL aplica una restricción de exclusión para impedir cruces en la misma cancha y permitir reservas contiguas. La confirmación al cliente por WhatsApp es manual.

Para crear cuentas propias, ejecuta `manage.py createsuperuser` con el Python del entorno virtual. Desde `/admin/`, crea los usuarios y asígnalos al grupo **Administración** o **Trabajadores**. El panel técnico de Django se usa para gestionar cuentas.

### Recorrido del Sprint 2

1. Entra como administradora y abre **Configuración → Tarifas por cancha**. Configura una tarifa ficticia de **S/ 60,00 por hora** para la Cancha 1.
2. Entra como trabajador y guarda una reserva de **90 minutos** en un intervalo libre. Comprueba que el importe estimado y el importe guardado sean **S/ 90,00**.
3. Desde el detalle de esa reserva, pulsa **Registrar pago** y guarda un abono ficticio de **S/ 30,00** en efectivo. Comprueba el estado **Parcial** y el saldo de **S/ 60,00**. En **Pagos y deudas**, la reserva debe aparecer en **Con deuda**.
4. Registra el saldo restante como un abono ficticio en Yape. Comprueba que la reserva pase a **Pagado**, que quede en el filtro **Pagadas** y que su detalle muestre ambos abonos y sus autores.

El cálculo prorratea por minuto y redondea a céntimos. Cada reserva conserva el importe y la tarifa de ese momento. Una reserva previa a la migración o creada sin tarifa aparece como **Por definir**. Administración puede aplicar la tarifa actual desde su detalle cuando corresponda. El servidor rechaza abonos superiores al saldo y el reenvío de un formulario ya guardado no duplica el cobro. Yape se registra como medio y el personal verifica el cobro manualmente.

Las reglas de prorrateo y abonos corresponden al MVP. Tarifas por franjas o vigencias, ajustes de importe, reversión de cobros y reglas específicas para adelantos quedan por validar con el negocio.

### Recorrido del Sprint 3

1. Registra uno o más cobros ficticios con sus fechas efectivas. Entra como administradora y abre **Cierre diario**. Elige la fecha y comprueba los totales en efectivo y Yape. Los ingresos del día pueden corresponder a reservas de otras fechas.
2. Abre **Cotejar con efectivo y Yape**. Ingresa los importes revisados y comprueba si coinciden, sobran o faltan. El cotejo es una consulta y no guarda un cierre definitivo. El saldo de las reservas programadas para ese día considera abonos hasta la fecha consultada y el estado actual de cada reserva.
3. Abre el detalle de una reserva futura como administradora y pulsa **Reprogramar**. Elige una nueva fecha u hora y registra el motivo. El sistema vuelve a validar disponibilidad y conserva cancha, duración, importe y abonos.
4. Cancela una reserva antes de su inicio y verifica que el horario quede libre. Después de que termine el horario de una reserva, puedes registrar una inasistencia. Ambas acciones conservan el historial y los pagos previos. Si había abonos, los encontrarás en **Pagos y deudas → En revisión**. Las devoluciones quedan pendientes de una regla acordada con el negocio.

### Verificación final del Sprint 4

- En escritorio, **Pagos y deudas** conserva la tabla. En móvil, cada reserva muestra su importe, total abonado, saldo y estado, con la acción de cobro junto al resumen.
- **Cierre diario** permite consultar hoy o una fecha pasada. Una fecha vacía, inválida o futura enviada en la consulta muestra un error junto al campo y omite los resultados. Abrir el menú sin una fecha selecciona hoy.

## Pruebas y respaldo

```powershell
.\.venv\Scripts\python.exe manage.py test
```

El usuario de desarrollo debe poder crear una base temporal para las pruebas. La suite comprueba los permisos, los límites entre reservas, el cálculo de importe, el historial de tarifas, los abonos y las solicitudes simultáneas de reservas o cobros.

Para respaldar la base local con Compose:

```powershell
New-Item -ItemType Directory -Force backups
docker compose exec -T postgres pg_dump -U perugol -d perugol -Fc -f /tmp/perugol.dump
docker compose cp postgres:/tmp/perugol.dump backups/perugol.dump
```

Con un cliente PostgreSQL local, puedes usar `pg_dump -Fc -h 127.0.0.1 -p 55432 -U perugol -f backups/perugol.dump perugol`. El archivo incluye datos de clientes. Guárdalo fuera de Git.

Para ensayar recuperación de datos de la aplicación en local, el Sprint 4 exportó `auth.group auth.user reservas` con `manage.py dumpdata --natural-foreign --natural-primary` y los importó con `manage.py loaddata` a otra base PostgreSQL recién migrada. En Windows, ejecuta Python con `-X utf8` para mantener los acentos en el archivo. Apunta `PGDATABASE` a la base de origen al exportar y a una base local desechable al importar. Una exportación que incluye usuarios también puede contener hashes de contraseñas. Para un respaldo completo de la base, usa PostgreSQL.

La revisión de otro integrante y la demo con la administradora quedan pendientes según la Definición de Terminado propuesta.

## Demo externa en Vercel

Importa el repositorio como proyecto Django. Usa una base PostgreSQL dedicada a la demo que admita `btree_gist`. Configura `DATABASE_URL` y `DJANGO_SECRET_KEY` como secretos de Vercel. Django desactiva el modo de desarrollo en Vercel. Para un dominio personalizado, agrega el nombre del dominio sin esquema a `DJANGO_ALLOWED_HOSTS`.

Ejecuta `manage.py migrate` y `manage.py createsuperuser` desde un entorno autorizado con `DATABASE_URL` de la demo y `DJANGO_DEBUG=0`. Después, crea cuentas de trabajador desde `/admin/` para los participantes. Usa datos ficticios en esta base.

Al actualizar una demo del Sprint 1, aplica primero la migración `reservas.0003_tarifas_y_pagos` a la base de la demo. Conserva las reservas y deja su importe sin definir hasta que Administración lo confirme. Publica el código del Sprint 2 después de aplicar la migración y prueba los cobros con datos ficticios.

Para publicar el Sprint 3, aplica también `reservas.0004_cierre_y_cambios_reserva` en la base de la demo. Comprueba el cierre, los cambios de reserva y el historial con datos ficticios. Si necesitas revertir, conserva el esquema migrado y revisa el tratamiento de los nuevos estados antes de volver al código del Sprint 2.

## Crédito de la fotografía

La imagen de los encabezados es una [fotografía de Charles Kitenge](https://unsplash.com/photos/an-aerial-view-of-a-soccer-field-in-a-stadium-Bzkr4FrzHFo), publicada bajo la [licencia de Unsplash](https://unsplash.com/license). La aplicación sirve una copia optimizada desde sus archivos estáticos.
