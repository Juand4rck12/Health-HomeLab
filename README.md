# Health-HomeLab

Panel web en español para consultar un Ubuntu Server personal. Muestra recursos, sensores, almacenamiento y salud de servicios desde una interfaz adaptable. La captura ocurre por solicitud, con actualización manual por defecto y sondeo opcional mientras la pestaña está visible.

## Demo en Windows

Desde PowerShell, con Python 3.12 o una versión compatible instalada.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:MONITOR_MODE = 'demo'
$env:MONITOR_SCENARIO = 'warning'
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

Abre [el panel local](http://127.0.0.1:8000). Si PowerShell restringe la activación, ejecuta los mismos comandos con `.\.venv\Scripts\python.exe` en lugar de `python` después de crear el entorno.

El indicador **Modo demostración** identifica los datos simulados. Para cambiar de escenario, selecciona `normal`, `warning`, `critical` o `unavailable` en `MONITOR_SCENARIO` y reinicia la aplicación. Las capturas de la demo son deterministas.

## Modo real en Ubuntu

Instala Python 3.12 o una versión compatible con soporte para `venv`. Usa una cuenta de servicio sin root. Ubuntu incluye systemd para consultar unidades cuando el sistema lo permite. `lm-sensors` es opcional. `smartmontools` y el CLI de Docker se necesitan solo para sus respectivas integraciones.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export MONITOR_MODE=real
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

Accede mediante el bucle local o un túnel SSH autorizado. Una puesta en servicio pública requiere autenticación delante del panel. Los nombres de procesos, interfaces, direcciones y servicios son datos de infraestructura.

## Despliegue en juan-svr

Ubuntu ejecuta FastAPI y sirve el panel y su API desde el mismo origen. Usa tu túnel existente para llegar al servicio local y Cloudflare Access para autorizar usuarios. El proceso que lee sensores, discos y servicios debe ejecutarse en el equipo monitoreado. Cloudflare Pages y Netlify pueden alojar una interfaz estática, pero por sí solos no pueden consultar el hardware de juan-svr. En este proyecto, Uvicorn sirve también la interfaz.

### 1. Clonar la versión publicada y preparar el entorno

Después del merge de `dev` a `main`, conéctate por SSH e inicia sesión con tu cuenta de administración habitual.

```bash
sudo apt update
sudo apt install git curl python3-venv
sudo install -d -m 0755 -o "$(id -un)" -g "$(id -gn)" /opt/health-homelab
git clone --branch main https://github.com/Juand4rck12/Health-HomeLab.git /opt/health-homelab
cd /opt/health-homelab
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin homelab-monitor
```

Ejecuta `useradd` una vez. Si el repositorio es privado, usa un acceso GitHub de solo lectura, por ejemplo una clave de despliegue, y la URL SSH correspondiente. Mantén las credenciales fuera del archivo de configuración y del repositorio. La cuenta de servicio solo necesita leer y ejecutar en `/opt/health-homelab`.

### 2. Mantener el panel activo con systemd

Crea `/etc/health-homelab.env` con `sudoedit /etc/health-homelab.env`.

```ini
MONITOR_MODE=real
MONITOR_SERVICES=ssh.service,docker.service,cloudflared.service
MONITOR_SMART_HELPER=0
MONITOR_DOCKER_HELPER=0
```

Si el túnel corre en un contenedor, ajusta la lista de unidades a los servicios que realmente ejecutas en systemd. Con la integración Docker habilitada, verás el túnel en el listado de contenedores.

Crea `/etc/systemd/system/health-homelab.service` con `sudoedit` y este contenido.

```ini
[Unit]
Description=Health-HomeLab
After=network.target

[Service]
Type=simple
User=homelab-monitor
Group=homelab-monitor
WorkingDirectory=/opt/health-homelab
EnvironmentFile=/etc/health-homelab.env
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/opt/health-homelab/.venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
Restart=on-failure
RestartSec=3s
PrivateTmp=true
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now health-homelab
sudo systemctl status health-homelab --no-pager
curl -fsS http://127.0.0.1:8000/api/availability
curl -fsS http://127.0.0.1:8000/api/overview
```

La primera consulta debe indicar el modo `real`. La segunda debe devolver el nombre y las lecturas de tu equipo. Si falla, consulta `sudo journalctl -u health-homelab -n 80 --no-pager`. Si el puerto 8000 está ocupado, elige otro y actualízalo en la unidad, en los comandos de prueba y en el origen configurado en Cloudflare.

### 3. Conectar el túnel y restringir el acceso

1. Elige un subdominio como `estado.tudominio.com`. En Cloudflare Zero Trust, crea primero una aplicación de Access de tipo **Self-hosted** para ese hostname completo, sin limitarla a una ruta. Añade una política **Allow** para tu correo o grupo y configura el método de inicio de sesión. Así también quedan protegidas las rutas `/api/*`.
2. En el túnel existente, añade una **Published application** para el mismo subdominio con origen `http://127.0.0.1:8000`. Eso supone que `cloudflared` corre directamente en juan-svr o comparte la red del host. Activa **Protect with Access** para validar el token en el conector. Usa el nombre de tu equipo de Zero Trust y la audiencia (AUD) de esa aplicación de Access.
3. Si administras el túnel con un archivo local, incorpora una regla `ingress` con ese hostname y servicio antes de la regla final. Configura `originRequest.access` con `required: true`, `teamName` y el valor de audiencia `audTag` de la aplicación. Si el subdominio aún no tiene registro DNS, crea un CNAME hacia `<UUID-del-túnel>.cfargotunnel.com`. Usa la configuración vigente del túnel y su mecanismo de recarga para conservar las rutas existentes.
4. Abre el subdominio en una ventana privada. Antes de iniciar sesión, tanto `/` como `/api/overview` deben pedir autenticación. Después de iniciar sesión con la cuenta autorizada, el panel debe abrir en modo real. Mantén Uvicorn en loopback y el puerto 8000 cerrado al exterior.

En un contenedor con red bridge, `127.0.0.1` corresponde al propio contenedor. Confirma cómo corre el conector antes de añadir la ruta. Para conservar el origen en loopback, un conector en el host o con red de host puede alcanzarlo. Si tu conector corre en otra máquina, necesitas un origen privado alcanzable desde esa máquina y una regla de red que limite el acceso al conector.

[Configuración de Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/get-started/) · [Publicación de una aplicación protegida con Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/)

### 4. Activar SMART o Docker cuando los necesites

Primero verifica que el panel y Access funcionan. Luego instala solo las utilidades deseadas y aplica las reglas específicas de la sección [Accesos opcionales](#accesos-opcionales). Si activas SMART, instala `smartmontools`. Para Docker, utiliza el motor y el CLI ya instalados.

Las utilidades usan `sudo` con rutas fijas y autorización independiente. Si habilitas alguna, crea un ajuste con `sudo systemctl edit health-homelab` que permita ese uso de `sudo`.

```ini
[Service]
NoNewPrivileges=false
```

Activa en `/etc/health-homelab.env` solo la integración instalada. Ejecuta `sudo systemctl daemon-reload` y `sudo systemctl restart health-homelab`. Comprueba su resultado con `curl -fsS http://127.0.0.1:8000/api/smart` o `curl -fsS http://127.0.0.1:8000/api/docker`. Si desactivas ambas, elimina el ajuste creado para `NoNewPrivileges`, conserva el valor `true` de la unidad y retira sus reglas de sudoers.

### 5. Actualizar desde main

```bash
cd /opt/health-homelab
git pull --ff-only origin main
.venv/bin/python -m pip install -r requirements.txt
sudo systemctl restart health-homelab
curl -fsS http://127.0.0.1:8000/api/availability
```

Las utilidades opcionales se instalan fuera del repositorio. Si una actualización las cambia, revisa sus diferencias y vuelve a instalar manualmente la versión correspondiente. Antes de dar por terminado el despliegue, comprueba SMART, Docker, los sensores y el acceso desde el dominio en el equipo real.

## Configuración

`.env.example` enumera las variables. Expórtalas en la sesión o desde la configuración del servicio antes de iniciar Uvicorn.

| Variable | Valor y significado |
|---|---|
| `MONITOR_MODE` | Obligatoria. `real` o `demo`. |
| `MONITOR_SCENARIO` | Escenario de demo. Predeterminado `warning`. |
| `MONITOR_SERVICES` | Unidades separadas por coma. Predeterminado `ssh.service,docker.service,cloudflared.service`. |
| `MONITOR_CPU_WARN` | Uso de CPU igual o superior al 90 %. Una muestra describe ese instante. |
| `MONITOR_MEMORY_WARN` | RAM disponible igual o inferior al 10 %. |
| `MONITOR_SWAP_WARN` | Intercambio utilizado igual o superior al 80 %. |
| `MONITOR_DISK_WARN` | Uso de un montaje igual o superior al 90 %. |
| `MONITOR_TEMP_WARN` | Umbral alto de 80 °C si el equipo carece de ese umbral. |
| `MONITOR_BATTERY_WARN` | Capacidad de carga completa igual o inferior al 60 % de la capacidad de diseño. |
| `MONITOR_SMART_HELPER` / `MONITOR_DOCKER_HELPER` | `0` deshabilitada, `1` habilitada. Cada integración se activa por separado. |

## Accesos opcionales

El administrador puede instalar cada utilidad tras revisar su código. Los archivos y directorios de la ruta instalada deben pertenecer a root y quedar fuera del control de la cuenta de la aplicación. Usa solo las reglas correspondientes a las integraciones activadas.

```bash
sudo install -d -o root -g root -m 0755 /usr/local/libexec
sudo install -o root -g root -m 0755 tools/health-homelab-smart /usr/local/libexec/health-homelab-smart
sudo install -o root -g root -m 0755 tools/health-homelab-docker /usr/local/libexec/health-homelab-docker
sudo visudo -f /etc/sudoers.d/health-homelab
```

Ejemplo para la cuenta de servicio `homelab-monitor`. Sustituye el nombre por el de la cuenta dedicada. Las comillas vacías impiden pasar argumentos.

```sudoers
homelab-monitor ALL=(root) NOPASSWD: /usr/local/libexec/health-homelab-smart ""
homelab-monitor ALL=(root) NOPASSWD: /usr/local/libexec/health-homelab-docker ""
```

Valida la configuración con `sudo visudo -c`. Desde la cuenta de servicio, comprueba que cada utilidad habilitada responde por su ruta fija mediante `sudo -n -- /usr/local/libexec/health-homelab-smart` o su equivalente para Docker. Después exporta la variable correspondiente y reinicia la aplicación. Las utilidades requieren `/usr/bin/python3` y las rutas de Ubuntu `/usr/sbin/smartctl` y `/usr/bin/docker`. Docker usa el socket local únicamente dentro de su utilidad. Mantén la cuenta del panel fuera del grupo `docker`.

SMART descubre los discos físicos actuales y futuros desde el sistema. Implementa lectura SATA nativa y NVMe. Los puentes USB y otros transportes sin un método seguro verificado conservan su información de inventario con SMART no disponible. SATA usa la comprobación del modo de energía con tipo explícito y omite la lectura en reposo o si la comprobación carece de soporte. NVMe se omite si el estado de suspensión es visible en sysfs. La compatibilidad depende del dispositivo y debe verificarse en el equipo. Las utilidades se ejecutan solo por solicitud y no ejecutan autopruebas, reparaciones ni operaciones sobre contenedores.

## Lecturas, intervalos y estado

- El panel solicita los grupos en paralelo y presenta cada resultado al llegar. **Actualizar** permanece disponible mientras una consulta está en curso. Los clics simultáneos comparten el trabajo activo del grupo.
- La actualización automática ofrece 10, 30 y 60 segundos. SMART, Docker, procesos e inventario se solicitan automáticamente como máximo una vez por minuto en cada vista. Ocultar la pestaña o cerrar la página detiene el sondeo. Al volver a una pestaña visible se respeta el intervalo.
- La vista conserva las últimas lecturas válidas cuando falla una actualización. Una advertencia desactualizada permanece en el resumen con su hora de captura hasta que se recibe evidencia nueva. El estado general también informa cuando la cobertura es parcial.
- La RAM disponible guía la detección de presión. Las tasas de red y disco se calculan con diferencias de contadores sobre tiempo transcurrido. CPU y procesos usan una ventana corta de muestreo. Las cifras por proceso pueden superar el 100 % si usa varios núcleos.
- Los valores térmicos conservan los identificadores de origen. Tctl es una lectura de control térmico. La batería solo muestra salud cuando hay capacidades compatibles y autonomía cuando la fuente la informa.
- Una evaluación SMART aprobada puede coexistir con errores históricos. Los campos específicos de fabricante sin una identificación conocida se omiten. El resumen de capacidad usa el montaje principal y el inventario muestra capacidad física por disco.

## API y estructura

La interfaz y la API comparten un origen. Consulta el contrato JSON en `/openapi.json`.

| Ruta GET | Resultado |
|---|---|
| `/api/availability` | Disponibilidad de la aplicación y modo. No activa colectores. |
| `/api/overview` | Identidad, tiempo activo, RAM, swap, sensores y montajes. |
| `/api/activity` | CPU muestreada, red y actividad de disco. |
| `/api/hardware` | CPU física, unidades de almacenamiento y alimentación. |
| `/api/services` | Unidades systemd configuradas. |
| `/api/processes` | Conteo y principales procesos por CPU y RAM. |
| `/api/smart` | Evaluación, atributos conocidos, errores y resultados recientes. |
| `/api/docker` | Contenedores, puertos, estado y estadísticas cuando estén disponibles. |

Cada grupo devuelve `mode`, `group`, `captured_at`, `components`, `findings`, `health` y `limited`. Cada componente indica su origen, disponibilidad, motivo cuando proceda y métricas con unidad. Una respuesta HTTP correcta indica que se atendió la consulta. Los campos de salud describen los hallazgos y la cobertura.

El proyecto usa Python, FastAPI, Uvicorn y psutil. `app/core.py` define contratos y reglas de salud reutilizables. `app/linux.py` y `app/demo.py` obtienen lecturas. `app/integrations.py` consume las utilidades de `tools/`. `app/main.py` reúne rutas, deduplicación y archivos estáticos. `app/static/` usa HTML, CSS y JavaScript con recursos locales.

## Pruebas y diagnóstico

```text
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Si el servidor no arranca, comprueba el modo explícito y el entorno virtual. Si el panel carga sin lecturas, abre `/api/availability` y `/api/overview` y revisa sus respuestas. Para SMART o Docker, comprueba la salida de la utilidad como la cuenta del servicio y el motivo que devuelve su grupo. Un sensor ausente, un disco dormido o un permiso revocado pueden producir datos parciales con la API operativa.

El objetivo orientativo es mantener menos de 100 MiB en reposo. La demo en Windows con Python 3.14.3 y un solo proceso registró 55,1 MiB de memoria residente después de la prueba de navegador. El contador de CPU del proceso no aumentó durante una muestra de tres segundos sin solicitudes. La validación de producción requiere repetir la medición en juan-svr y verificar sensores AMD, batería, systemd, Docker, permisos, discos en reposo y adaptadores reales.

La fase 2 podrá reutilizar los colectores y el evaluador de salud desde un bot de Telegram. El despliegue, Cloudflare, alertas periódicas e histórico persistente quedan para etapas posteriores.

Referencias de las integraciones. [Manual de smartctl](https://manpages.debian.org/bookworm/smartmontools/smartctl.8.en.html), [estadísticas de Docker](https://docs.docker.com/reference/cli/docker/container/stats/) y [controlador k10temp](https://docs.kernel.org/hwmon/k10temp.html).
