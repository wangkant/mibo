<p align="center"><sub><a href="../../README.md">English</a> · <a href="../../README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <b>Español</b> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.pt-BR.md">Português</a> · <a href="README.ru.md">Русский</a></sub></p>

<p align="center"><img src="../../mibo/static/app.png" alt="" width="80" height="80"></p>

<h1 align="center">Mibo</h1>

<p align="center"><b>Un agente de IA personal de código abierto para su equipo</b></p>

<p align="center">Mibo elabora documentos, organiza archivos, investiga en la web y ejecuta tareas programadas.<br>En Windows, también trabaja en su navegador y en otros programas, y le indica en pantalla dónde hacer clic.</p>

<p align="center"><a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="windows-dark.svg"><img src="windows.svg" alt="Descargar para Windows" height="46"></picture></a>&nbsp;&nbsp;<a href="https://github.com/wangkant/mibo/releases/latest"><picture><source media="(prefers-color-scheme: dark)" srcset="mac-dark.svg"><img src="mac.svg" alt="Descargar para macOS" height="46"></picture></a></p>

<p align="center"><sub>Windows 10 y 11 · macOS con chip de Apple · <a href="#ejecutar-desde-el-código-fuente">Linux desde el código fuente</a> · Gratis · Apache License 2.0</sub></p>

<p align="center"><picture><source media="(max-width: 640px)" srcset="hero-en-phone.webp"><img src="hero-en.webp" alt="La ventana de Mibo, en inglés. A la izquierda, la petición de una presentación a partir de las ventas del cuarto trimestre guardadas en Documentos y la respuesta con el archivo terminado. A la derecha, las diapositivas: una portada, los resultados en cifras y un gráfico por mes." width="100%"></picture><br><sub>Mibo en Windows, en inglés, con contenido de ejemplo</sub></p>

## Funciones

**Documentos**<br>
Crea presentaciones, documentos de Word, libros y gráficos con un diseño propio, todos editables en Office. Amplía presentaciones y plantillas existentes. No necesita Office ni Python.

**Archivos**<br>
Busca, organiza y edita archivos del equipo. Cada respuesta enumera sus cambios, que se pueden deshacer.

**Navegador y programas de escritorio (Windows)**<br>
Rellena formularios, compara páginas y completa otras tareas en su propio navegador, donde ya tiene la sesión iniciada, y en los programas instalados. Una pequeña barra en la parte superior de la pantalla muestra el paso actual y permite detener el trabajo en cualquier momento. Probado con Edge, Chrome y Firefox.

**Indicaciones en pantalla (Windows)**<br>
Muestra dónde hacer clic y qué escribir mediante líneas, flechas y notas breves sobre la ventana que está usando. Usted realiza cada paso y puede dejar el resto en manos de Mibo.

<p align="center"><img src="works-en.webp" alt="Mibo rellena en el navegador el formulario de una biblioteca para reservar una sala de reuniones. La barra superior muestra el paso actual y un botón para detenerlo." width="410"> <img src="shows-en.webp" alt="Mibo muestra cómo renovar libros de la biblioteca: un círculo alrededor del botón «Renew all» con una nota breve. La barra superior permite dejar el resto en manos de Mibo." width="410"></p>

**Investigación en la web**<br>
Busca en la web, lee páginas y documentos, y responde con enlaces a las fuentes. No requiere una cuenta de búsqueda.

**Tareas programadas**<br>
Ejecuta tareas a las horas indicadas, vigila los cambios en páginas web, precios y carpetas, y entrega los resultados en el chat o en su teléfono.

<p align="center"><img src="files-en.webp" alt="Una carpeta de descargas ordenada por tipo: once archivos movidos, enumerados uno a uno, con la opción de deshacer" width="410"> <img src="schedule-en.webp" alt="Un resumen diario de noticias: la tarea programada y su primer resultado a la mañana siguiente, con enlaces a las fuentes" width="410"></p>

**Acceso rápido**<br>
Se abre sobre cualquier programa con Ctrl+Alt+Espacio en Windows o ⌃⇧Espacio en Mac.

**Memoria**<br>
Conserva datos y planes de sus conversaciones para tareas posteriores. Puede modificarlos o eliminarlos en cualquier momento.

**Habilidades y conectores**<br>
Añade capacidades mediante habilidades `SKILL.md` y acceso a correo, calendarios, notas y otros servicios mediante conectores MCP.

**Agentes y personajes**<br>
Permite crear varios agentes, cada uno con sus instrucciones y sus conversaciones. Puede añadir otros personajes como paquetes o crearlos con el [kit de diseño de personajes](../../docs/character-kit/README.md) (en inglés).

## Privacidad y seguridad

- **Almacenamiento local:** Las conversaciones, la memoria y los inicios de sesión se guardan en su equipo. No se necesita una cuenta de Mibo.
- **Envío de datos:** El contenido necesario para una respuesta se envía al proveedor de modelos que elija. Con un modelo local, no sale de su equipo. [Datos y red](../../.github/SECURITY.md) (en inglés)
- **Revisión de acciones:** Las acciones que solo leen o se pueden deshacer se ejecutan directamente. Las demás pasan antes por una revisión independiente, que recibe su petición y la acción, pero no el texto completo de las páginas y los archivos leídos.
- **Confirmación:** Los pagos, las eliminaciones permanentes, los cambios en la seguridad de una cuenta, la concesión de acceso, la entrega de datos personales y los envíos con efecto legal requieren su confirmación cada vez.
- **Credenciales:** Mibo no introduce contraseñas, códigos de verificación ni datos de pago. Esos pasos los realiza usted.
- **Deshacer:** Los cambios en archivos se pueden deshacer durante un máximo de 30 días. Los archivos que no se pueden restaurar se enumeran.

El modelo que usted elige realiza las revisiones, que pueden contener errores. En su navegador, Mibo puede usar todas las cuentas con la sesión iniciada y no ve lo que una página envía en segundo plano. Compruebe el resultado de las tareas importantes. [Permisos y reglas de revisión](RULES.es.md)

## Modelos y costes

Mibo es gratuito. El uso de los modelos está sujeto a las condiciones y los precios del proveedor que elija.

| Conexión | Coste y requisitos |
|---|---|
| **Clave de API** | La factura el proveedor; en Mibo se puede fijar un límite mensual. La aplicación presenta 16 proveedores por nombre y admite cualquier otra dirección compatible con OpenAI. Gemini, Groq, OpenRouter y Zhipu GLM incluyen una cuota gratuita. |
| **Inicio de sesión** en OpenAI u OpenRouter | OpenAI: requiere ChatGPT Go, Plus, Pro o Business; el uso cuenta para los límites del plan. OpenRouter: modelos gratuitos, con 50 solicitudes al día. Una tarea puede usar varias solicitudes, y algunos proveedores conservan los datos que reciben. |
| **Modelo local** en LM Studio u Ollama | Gratis. Requiere una longitud de contexto de 32 000 o más. |

Todas las funciones, salvo la conversación y la búsqueda web, requieren un modelo compatible con llamadas a herramientas.

## Instalación

1. Descargue la [última versión](https://github.com/wangkant/mibo/releases/latest) y ábrala.
   - **Windows**<br>
     El instalador no tiene firma de código: si SmartScreen lo detiene, elija **Más información** y después **Ejecutar de todas formas**.
   - **macOS**<br>
     Arrastre `mibo.app` a Aplicaciones. La aplicación no está notarizada: la primera vez que la abra, elija **Abrir igualmente** en Ajustes del Sistema › Privacidad y seguridad.
2. Conecte un modelo en la primera pantalla.
3. Escriba una tarea, por ejemplo, `Ordena mi carpeta de descargas por tipo`.

GitHub Actions [compila las versiones a partir de este repositorio](https://github.com/wangkant/mibo/actions/workflows/release.yml). La aplicación avisa de las versiones nuevas. Sus datos se guardan en la carpeta `mibo` de su carpeta de usuario y se conservan al desinstalar, salvo que elija eliminarlos.

### Requisitos del sistema

| Plataforma | Requisitos | Navegador, programas de escritorio e indicaciones en pantalla |
|---|---|---|
| **Windows** | Windows 10 u 11, x64. Sin permisos de administrador. | Compatible |
| **macOS** | Chip de Apple | No compatible |
| **Linux** | Python 3.10–3.14, [desde el código fuente](#ejecutar-desde-el-código-fuente) | No compatible |

Las tareas programadas se ejecutan mientras Mibo está en funcionamiento. Una tarea perdida se ejecuta una vez cuando Mibo vuelve a estar disponible.

### Ejecutar desde el código fuente

<details>
<summary>Instrucciones para Linux y macOS</summary>

<br>

En Debian y Ubuntu, instale primero los paquetes del sistema necesarios:

```bash
sudo apt install git python3-venv libegl1 libnss3 \
  libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxkbcommon-x11-0
```

Después, instale e inicie Mibo:

```bash
git clone https://github.com/wangkant/mibo
cd mibo
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[app,web]"
mibo
```

</details>

## Documentación

[Registro de cambios](../../CHANGELOG.md) (en inglés) · [Permisos y reglas de revisión](RULES.es.md) · [Política de seguridad y flujos de datos](../../.github/SECURITY.md) (en inglés)

## Colaborar

Comunique problemas y proponga funciones en [Issues](https://github.com/wangkant/mibo/issues). El entorno de desarrollo y las pruebas se describen en la [guía de colaboración](../../.github/CONTRIBUTING.md) (en inglés). Comunique las vulnerabilidades de forma privada, como indica la [política de seguridad](../../.github/SECURITY.md) (en inglés).

## Licencia

Copyright Qiankang (Kant) Wang. Mibo se distribuye con la licencia [Apache License 2.0](../../LICENSE). Los componentes de terceros conservan [sus propias licencias](../../NOTICE), y las ilustraciones de los paquetes de personajes tienen la licencia [CC BY-NC-SA 4.0](../../data/characters/README.md). Mibo se ofrece «tal cual», sin garantía de ningún tipo. Es un proyecto independiente, sin relación con las empresas mencionadas en esta página.

<a href="https://github.com/wangkant/mibo/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/wangkant/mibo/ci.yml?branch=main&style=flat-square&label=CI" alt="CI"></a> <a href="https://github.com/wangkant/mibo/releases/latest"><img src="https://img.shields.io/github/v/release/wangkant/mibo?style=flat-square&label=Release" alt="Release"></a>
