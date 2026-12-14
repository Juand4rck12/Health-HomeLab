# Health-HomeLab · Plan técnico de la fase 1

[Documento de planificación](https://chatgpt.com/space/page_a61fcbaad5608191a5d812615226ac05) · [Plan técnico](https://chatgpt.com/space/page_e3d1fcb53730819186591fed0134b2df)

La fase 1 entregará un panel funcional de solo lectura. El primer recorrido verificable será abrir la demo en Windows, recibir datos de la API y actualizar el resumen mientras SMART sigue pendiente. Después se conectarán los colectores reales sin cambiar la interfaz.

La rama `dev` solo contiene `README.md` al planificar. Los nombres de rutas y archivos, la muestra inicial de 0,5 s y el límite de cinco procesos son propuestas técnicas ajustables. Los seis bloques forman una sola entrega.

## 1. Fundamentos y primera consulta

- [x] Preparar Python 3.12 compatible, `.venv`, dependencias mínimas de ejecución y pruebas separadas, `.gitignore` y `.env.example` sin secretos. Conservar los archivos ajenos al cambio.
- [x] Servir la API y `app/static` desde FastAPI con un único proceso Uvicorn y localhost por defecto. Usar HTML, CSS, módulos JavaScript, Fetch e iconos locales. Sin compilación, Node, CDN, base de datos ni tareas periódicas.
- [x] Separar configuración, rutas, esquemas, proveedores, colectores y reglas de salud bajo `app/`. Mantener código, comentarios e identificadores en inglés y textos visibles en español. Validar modo explícito, servicios, umbrales y límites. Rechazar un modo inválido.
- [x] Conectar una primera respuesta de demostración al resumen. Incluir modo, grupo, hora de captura con zona, origen, unidad, disponibilidad, valor y motivo de cualquier limitación. Distinguir cero de dato ausente. Omitir detalles internos de errores.

**Comprobación.** Arrancar la aplicación y pedir recursos estáticos no dispara colectores. Una solicitud al resumen sí los activa. Una respuesta HTTP correcta solo confirma que la aplicación responde.

## 2. Mediciones y evaluación de salud

Depende del contrato del bloque 1. Los colectores y las reglas se podrán probar sin FastAPI, navegador ni Telegram.

- [x] Obtener nombre del equipo, distribución, versión, kernel, arquitectura, fecha del servidor, arranque, tiempo activo y carga de 1, 5 y 15 minutos. Detectar modelo, fabricante, núcleos físicos y lógicos y frecuencias disponibles.
- [x] Compartir una ventana real de muestreo para CPU total y por núcleo, tráfico y actividad de disco. Calcular tasas por diferencia de contadores y tiempo monotónico transcurrido. Descartar intervalos inválidos y contadores reiniciados. Separar totales, tasas y velocidad negociada.
- [x] Mostrar RAM total, usada, disponible, libre, caché y búferes. Evaluar presión con memoria disponible y mostrar swap por separado. Distinguir una muestra alta de CPU de una sobrecarga sostenida.
- [x] Detectar sensores con psutil, sysfs y lm-sensors cuando haga falta. Identificar Tctl, etiquetas ambiguas, ventiladores y umbrales del equipo. Identificar los límites configurables de la aplicación cuando falten los del hardware.
- [x] Relacionar discos físicos, particiones y montajes sin sumar dos veces capacidad ni incluir sistemas virtuales en el total físico. Mostrar modelo, tipo, capacidad, ocupación, espacio disponible, sistema de archivos, montaje, temperatura y actividad cuando existan.
- [x] Enumerar interfaces, estado, IPv4 e IPv6, tráfico, errores y descartes sin pruebas externas. Mostrar batería, alimentación, carga, voltaje, corriente o potencia y autonomía fiable. Calcular salud únicamente con capacidades de diseño y carga completa compatibles. Evitar estimaciones del consumo total.
- [x] Consultar unidades systemd configurables y distinguir activo, detenido, fallido, ausente, inaccesible y sin permisos. Identificar n8n y Open WebUI por contenedor cuando corresponda. Separar procesos del resumen frecuente. Contar procesos y ordenar los cinco primeros por CPU y por RAM con PID y nombre, tolerando procesos que desaparezcan.
- [x] Centralizar reglas para CPU, temperatura, RAM, swap, espacio, SMART, batería y servicios. Emitir estado normal, advertencia, crítico, no disponible, desconocido o desactualizado con motivo. Priorizar críticos y advertencias y comunicar cobertura parcial por separado. Sin porcentaje global.

**Comprobación.** Probar cálculos con intervalos conocidos, caché recuperable, capacidades incompatibles, sensores ausentes y dispositivos que desaparecen. Una lectura desconocida nunca se interpreta como saludable por defecto.

## 3. Demo en Windows y modo real en Ubuntu

- [x] Implementar el mismo contrato para ambos proveedores. Generar datos deterministas de demo inspirados en juan-svr con escenarios normal, advertencia, crítico y no disponible. Mostrar «Modo demostración» de forma permanente.
- [x] Obtener información real desde psutil, procfs, sysfs y utilidades locales disponibles. Aislar las dependencias de Linux para poder iniciar la demo en Windows. En modo real, comunicar limitaciones sin sustituir datos por simulaciones.
- [x] Interpretar JSON de SMART, evaluación global, temperatura, horas, ciclos de encendido y carga, sectores reasignados, pendientes e incorregibles, errores reportados, ATA y CRC, último error y autopruebas previas. No atribuir significados genéricos a campos propios del fabricante.

**Caso de aceptación.** El ejemplo con PASSED, 6.299 errores ATA históricos, 3.379 incorregibles reportados, cero sectores pendientes, reasignados e incorregibles offline y una prueba extendida posterior satisfactoria debe mostrar una advertencia histórica. No demuestra un fallo actual ni justifica declarar el disco totalmente sano.

## 4. API y accesos restringidos

La API completa usa los contratos anteriores. La activación de permisos en el servidor queda para el despliegue.

- [x] Proponer rutas GET bajo `/api`. `/overview` devuelve el resumen rápido. `/activity` agrupa las tasas y CPU muestreadas. `/hardware`, `/services`, `/processes`, `/smart` y `/docker` aíslan el detalle. Cada grupo devuelve sus hallazgos y hora. Una ruta de disponibilidad no consulta hardware.
- [x] Ejecutar trabajo bloqueante fuera del bucle asíncrono, limitar concurrencia, duración y salida y compartir solo consultas costosas simultáneas equivalentes. Liberar la operación compartida al finalizar o fallar. No programar nuevas capturas desde el servidor.
- [x] Preparar dos utilidades independientes sin argumentos externos. Documentar instalación manual en rutas protegidas que la aplicación no pueda editar y autorización individual limitada a cada utilidad. Usar binarios absolutos, entorno controlado, ejecución sin intérprete de comandos y salida JSON filtrada. No autorizar ejecutables genéricos ni modificar permisos automáticamente.
- [x] SMART enumerará discos físicos locales actuales y futuros mediante metadatos del sistema. Validar cada dispositivo y transporte antes de leer. Evitar sondeos que lo despierten. Si está dormido o no se puede comprobar el reposo de forma segura, conservar el inventario y explicar la omisión. No lanzar pruebas, escaneos ni reparaciones.
- [x] Docker consultará únicamente el motor local y tomará una muestra puntual. Mostrar contenedores activos y detenidos, imagen, nombre, estado, tiempo activo, puertos, CPU, memoria y límites disponibles. Diferenciar falta de instalación, permisos y motor inaccesible. Conservar el estado independiente de docker.service.
- [x] Bloquear cualquier operación de administración o ejecución arbitraria. No exponer secretos, entorno, argumentos de procesos ni salida cruda de comandos. Mantener la API y los archivos estáticos en el mismo origen.

**Comprobación.** Simular comandos ausentes, datos malformados, tiempo agotado, permisos denegados y solicitudes concurrentes. Verificar que cada utilidad funciona de manera independiente y que la web sigue operativa sin ambas. Revisar rutas y campos devueltos.

## 5. Panel y actualización

- [x] Crear una interfaz oscura, compacta y adaptable. Encabezar con proyecto, equipo, estado general, última actualización válida y controles. Priorizar advertencias, CPU, RAM, temperatura principal, capacidad, tiempo activo y salud del disco. Ofrecer detalles desplegables para todos los módulos.
- [x] Usar contraste accesible, texto junto al color, navegación por teclado y renderizado seguro de cadenas del sistema. Incluir carga, vacío, error, falta de acceso y dato desactualizado. Evitar gráficas sin historial.
- [x] Al abrir, solicitar los grupos de forma independiente y mostrar cada respuesta al llegar. «Actualizar» estará disponible en modo manual y automático. Reutilizar una petición en curso del mismo grupo sin duplicarla. Una actualización manual podrá solicitar datos nuevos aun dentro del intervalo automático.
- [x] Iniciar «Actualización automática» apagada con 10 s seleccionados. Permitir 10, 30 o 60 s. Limitar SMART, estadísticas Docker y otros grupos costosos a una consulta automática por minuto por grupo en la vista. Al ocultar o cerrar, detener el sondeo. Al volver, reanudar solo si estaba activo y respetar los plazos pendientes.
- [x] Mantener en la vista la última lectura válida por componente y su hora. Ante un fallo, conservar la advertencia en el resumen como «Desactualizada». Reevaluarla solo con una lectura válida del mismo componente. No guardar historial entre visitas ni mezclar lecturas de dispositivos distintos.

**Comprobación.** A las 10:00 SMART registra una advertencia. A las 10:05 el disco duerme. El resumen conserva la advertencia con hora 10:00 aunque la RAM se actualice. Al recuperar SMART, el panel reemplaza la lectura y reevalúa el estado.

## 6. Validación y entrega

- [x] Ejecutar pruebas automatizadas de contratos, escenarios, cálculos, salud, SMART, fallos parciales, límites, permisos, ausencia de Docker, deduplicación y rutas. Comprobar con contadores de prueba que no hay capturas al iniciar ni en reposo.
- [x] En Windows, iniciar la demo desde el entorno virtual y probar la API real desde el navegador en escritorio y móvil. Verificar clics repetidos, respuestas lentas, pestaña oculta, reanudación, control manual, intervalos y recuperación. Comprobar que no se solicitan recursos externos.
- [x] Medir cuando sea posible memoria residente, CPU en reposo, tiempos del resumen y consultas pesadas. Registrar entorno, duración y resultados. La meta orientativa es menos de 100 MiB en reposo. Separar mediciones de Windows de resultados de Ubuntu.
- [x] Documentar en README la estructura, configuración, comandos de ambos modos, dependencias, API, fuentes, límites, permisos opcionales, actualización, diagnóstico y futura reutilización por Telegram. Entregar resumen de pruebas y pendientes.
- [x] Identificar como pendientes las verificaciones que requieran Ubuntu y hardware real. Incluir sensores AMD, batería, discos en reposo, adaptadores USB, Docker, systemd, permisos efectivos y consumo en juan-svr. No desplegar ni configurar Cloudflare durante esta fase.

**Cierre.** Revisar cambios frente al repositorio inicial. Separar pruebas aprobadas, fallos y validaciones pendientes. La entrega exige una aplicación funcional y documentada. Telegram, acciones de administración e historial persistente quedan fuera.

## Resultado

- Aplicación fase 1, demo y modo real implementados.
- 16 pruebas automatizadas aprobadas en Windows con Python 3.14.3. Edge verificó escritorio y ancho móvil, API real, actualización manual y automática, pausa al ocultar la pestaña y recuperación de una lectura SMART desactualizada.
- La demo registró 55,1 MiB de memoria residente. El contador de CPU no aumentó durante tres segundos en reposo.
- Validación pendiente en juan-svr para utilidades opcionales, sistema, hardware y consumo en reposo.
