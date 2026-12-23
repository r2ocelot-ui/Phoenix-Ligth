# Phoenix-Light · Versiones y revisiones

Registro de **versiones (Vx)** y **revisiones (Rx.y)**. Un bloque solo se
marca **🔵 OK** cuando el capitán lo ha probado en pantalla y funciona.
Hasta entonces queda 🧪 (verificada por Faro: tests + smoke + lint) o
🔨 (en curso).

## Cómo verificamos (doble visto bueno)
Cada bloque necesita **las dos** verificaciones para pasar a 🔵 OK:
1. 🧪 **Faro**: tests backend + smoke de endpoints + lint de JS.
2. 👁️ **Capitán**: lo prueba en pantalla y confirma que se ve y funciona.

Si ambas salen bien → 🔵 OK. Si una falla → se queda 🩹 con notas hasta
arreglarlo.

## Leyenda de prioridad / estado
- 🔴 **Urgente** — agujero real o bug crítico. Se hace ya.
- 🟡 **Prioritario** — importante para el siguiente hito, sin sangrar.
- 🟢 **No urgente** — hay que hacerlo, pero no bloquea nada.
- 🔵 **Completado** — Faro 🧪 + Capitán 👁️. Cerrado.
- 🔨 **En curso** — se está construyendo.
- 🧪 **Faro OK** — pasa tests/smoke/lint, falta visto bueno del capitán.
- 🩹 **Con notas** — funciona pero hay ajustes pendientes (se listan).

> Faro NO puede ver el render del navegador: valida código y backend.
> La verificación visual la hace siempre el capitán.

## Nomenclatura (versión / revisión / parche)
Versionado semántico estilo `V.R.P`, coherente con Hydra (`V8.3-R39`):
- **V — Versión** (mayor): cambia *qué es* el producto; puede romper
  compatibilidad. Ej.: `V1` (plataforma de alumbrado), `V2` (ecosistema).
- **R — Revisión** (menor): función nueva, mejora o endurecimiento, sin
  romper nada. Ej.: `V1.R1` (hardening sobre V1).
- **P — Parche**: solo repara un fallo, sin funcionalidad nueva.
  Ej.: `V1.R1.P1`.

Formato `V{n}.R{n}.P{n}`, omitiendo los ceros de cola: `V1` = `V1.R0.P0`;
`V1.R1` = primera revisión; `V1.R1.P1` = un arreglo sobre ella.

> Regla simple: ¿cambia *qué es*? → **V**. ¿lo mejora/añade sin romper?
> → **R**. ¿solo arregla un fallo? → **P**.

---

## V1 — Base operativa completa  ·  🧪 pendiente de verificación visual

Acumulado hasta 2026-06-11. Todo pasa 104/104 tests + smoke + JS lint.
Pendiente de que el capitán confirme en pantalla cada bloque:

| Bloque | Estado | Qué probar |
|---|---|---|
| Login 2 pasos (usuario+contraseña+PIN → patrón) | 🧪 | Entrar con phoenix/phoenix123/1234 + patrón 01258 |
| 2FA TOTP (Google Authenticator) | 🧪 | Menú usuario → "Mi 2FA" → escanear/clave → código |
| Anti-keylogger (cambiar credencial pide la actual) | 🧪 | Cambiar PIN/patrón |
| Anti-sabotaje (IP ban, siege, dispositivos) | 🧪 | Sección Seguridad |
| 7 rangos editables (Phoenix/Director/…) | 🧪 | Permisos → Rangos |
| Ficha del trabajador (4 packs + edición inline) | 🧪 | Permisos → desplegar usuario → ✎ Editar ficha. El demo `phoenix` ya viene relleno |
| Multi-tenant (cada Director ve solo su ciudad) | 🧪 | Crear proyecto + asignar |
| Inicio estilo Hydra (mapa + controles abajo) | 🧪 | **Mirar layout: leyenda al lado, herramientas+KPIs en fila** |
| Usuario arriba-derecha + reloj | 🧪 | Topbar |
| Ciudad flotante en el mapa (no la tapa el +/−) | 🧪 | Esquina del mapa |
| Herramientas mapa: ➕CM ➕Luminaria ✥Mover ✏Editar 🗑Eliminar | 🧪 | Caja de herramientas |
| Pestaña Luminarias (inventario) | 🧪 | Menú → Luminarias |
| Editor topología (CM/circuitos/luminarias) | 🧪 | Topología → clic CM |
| Ficha RF Light GEO (6 secciones, GPS, autocompletado) | 🧪 | Crear/editar luminaria |
| Pestaña Dispositivos (vinculación SICE) | 🧪 | Editor CM → Dispositivo |
| Pestaña Proyectos (solo Phoenix) | 🧪 | Permisos → Proyectos |
| Telemetría infra (temp/puerta/intrusión) | 🧪 | Cuadros + popup CM |
| Alarmas (eléctricas + físicas + consumo) | 🧪 | Dejar correr el demo |
| Dock de eventos (abajo derecha) | 🧪 | Esquina inferior |

**Cómo marcar OK:** cuando pruebes un bloque y vaya bien, dímelo
("el login OK", "la topología OK"…) y lo paso a 🔵 aquí. Cuando todos
estén 🔵, cerramos **V1** y la revisión **V1.R1** pasa a ser lo activo.

---

## V1.R1 — Hardening de seguridad y release  ·  🧪 en marcha

### ✅ Hecho — 🧪 a falta de tu visto bueno (👁️)
| Bloque | Estado | Qué probar |
|---|---|---|
| Multi-tenant en `/cabinets/{id}/relay`, `/dim`, `/emergency/all-on` | 🧪 | Un operador de Madrid no debe poder tocar cuadros de Barcelona (404, sin leak) |
| WebSocket `/ws` valida usuario + permiso + scope | 🧪 | Desactivar un usuario → su WS se cierra; un user de Madrid solo ve sus cuadros en el snapshot |
| Guard de producción del `jwt_secret` | 🧪 | Arrancar con `PHOENIX_DEMO_MODE=false` y `jwt_secret` por defecto → revienta el arranque |
| `tools/make_release.py` (paquete limpio estilo Hydra) | 🧪 | `python3 tools/make_release.py` → `dist/phoenix-cliente-<fecha>.zip` sin `.git/.venv/.db/tests` |
| `services/sun.py` + endpoint `/cabinets/{id}/sun` | 🔵 | **Verificado 13-jun**: `/sun` de CAB-001 da amanecer 04:45 UTC (06:45 Madrid) — correcto, offline |
| Tarifa por tramos → dimming por coste (`services/tariff.py` + `/tariff`) | 🧪 | `GET /tariff/now` y `/schedule`; recorta dimming en punta sin bajar del mínimo de seguridad |
| **V1.R1.P1** · Bug TZ de la tarifa corregido (`tariff_timezone` + `zoneinfo`) | 🧪 | UTC→hora local; en un server UTC los tramos ya NO salen 2 h corridos |
| Encendido automático astronómico, **sin fotocélula** (`/cabinets/{id}/auto-level`) | 🧪 | `sun.py` decide ON/OFF + perfil + tope de tarifa. De día→0, de noche→nivel |
| Licencia **Ed25519** + `LICENSE`/`EULA` + `GET /license` (`tools/make_license.py`) | 🧪 | keygen→sign→verify; cliente solo lleva clave pública. Off por defecto |
| Tarifa: **topes configurables** (`tariff_cap_punta/llano/valle`) | 🧪 | Ajustables por contrato vía settings; `GET /tariff/now` los refleja |
| **MQTT seguro de ejemplo** (`infra/mosquitto.prod.conf`) | 🧪 | TLS + auth + ACL por cuadro, sin tocar el demo (anónimo) |
| **Cabeceras de seguridad** HTTP (nosniff, Referrer-Policy, X-Frame-Options) | 🧪 | `GET /health` las devuelve; no rompen el render |
| Fix: botón **"+ Nuevo rango"** abría en blanco | 🧪 | Permisos → Rangos → "+ Nuevo rango" ahora abre el formulario |
| Rangos muestran su **nombre** (Director / Phoenix), no el id interno | 🧪 | Tabla de usuarios, ficha y topbar |
| Username **capitalizado** al mostrar (pepe→Pepe) + **login case-insensitive** | 🧪 | Crea "pepe", se ve "Pepe"; entra con pepe/Pepe/PEPE |
| Migración: usuario **`admin` heredado → `phoenix`** (si no hay phoenix) | 🧪 | BD vieja: el owner vuelve a ser phoenix con id 1, sin perder datos |
| UI: **asignar usuario a proyecto** (+ `project_id` expuesto → arregla el contador que daba 0) | 🧪 | Permisos → desplegar usuario → selector "Proyecto / ciudad" |
| Alta de proyecto: **autocompletar ciudad/CP** (Nominatim forward) | 🧪 | Buscar "Benidorm" o un CP → rellena nombre + sugiere código |
| **Multi-proyecto (N:N)**: un usuario cubre **varias ciudades** (cualquier rango) | 🧪 | Permisos → desplegar usuario → **casillas** de ciudades. Ve los cuadros de TODAS sus ciudades; el rango limita *qué* hace, los proyectos *dónde* |
| Migración admin id 1 → phoenix (conserva id) + multi-proyecto desde project_id | 🧪 | Reiniciar backend: admin viejo pasa a phoenix con su id |
| **Admin resetea/quita contraseña, PIN y patrón** + **regenera claves 2FA** (sin desactivar el 2FA) | 🧪 | Permisos → desplegar usuario → botones; solo sobre rangos **estrictamente inferiores** |
| 🔒 Fix de escalado: resetear credenciales ahora exige rango inferior | 🧪 | Antes un admin_proyecto podía resetear la contraseña del owner |
| Fix: `/projects` devuelve TODAS las ciudades del usuario (multi-proyecto) | 🧪 | Un director con varias ciudades las ve todas en el selector |
| Fix: **asignar CM a ciudad/proyecto** (antes los CM globales los veían todos) | 🧪 | Editar CM → selector "Ciudad / proyecto"; nuevo CM hereda la ciudad activa |
| **Etiqueta de versión/build** en panel (sidebar + login) | 🧪 | `Light · V1.R1 · build <hash>`; la versión se sube a mano en `core/version.py`, el build sale del commit. Si no cuadra, recarga Ctrl+F5 |
| **Hora local** en todo el panel + detección real de zona por ubicación (timezonefinder) | 🧪 | Reloj y tiempos en hora del despliegue; "auto" detecta Canarias/península/mundo |
| **Proyectos** como sección propia del menú | 🧪 | Menú → Proyectos (solo Director/Phoenix). Owner gestiona; Director ve sus ciudades en solo lectura |
| **V1.R1.P2** · Dimming manual no se pisaba con el programa horario | 🧪 | Control → mueve el slider y aplica; el cuadro queda "modo manual" y el programador no lo toca hasta darle "↻ Volver a automático" |
| Nominal del circuito **auto-suma** las luminarias (read-only) | 🧪 | Topología → Editar circuito → "Nominal (auto)" se actualiza al añadir/editar/borrar luminarias |
| Etiqueta de farola → "Farola 01" (2 dígitos, sin el prefijo del CM) | 🧪 | Ficha de luminaria; nuevo seed usa el formato corto |
| Fix: Luminarias en blanco con "Todos los cuadros" seleccionado | 🧪 | Menú → Luminarias: ahora muestra todas; el filtro estaba descartando todo por bug de `<option>` sin value |
| Seed: fases concretas (L1/L2) por circuito en lugar de "III" | 🧪 | Topología → Editar circuito: fase por defecto es L1; selector lista L1/L2/L3/III |
| **Dimming en 3 modos por cuadro: Manual / Programa / IA** | 🧪 | Control → selector de modo. Manual = operario manda; Programa = horario+lux; IA = sol+tarifa+lux+perfil de calle |
| **Motor IA de dimming (reglas offline, auditable)** | 🧪 | `dimming_controller.resolve_ai_level`: de día apagado, noche profunda baja, lux sube, tarifa recorta, suelo por perfil de vía |
| **Perfil de calle** por CM (arteria / residencial / paso) | 🧪 | Topología → ficha del CM → "Perfil de calle (modo IA)". Define el suelo de seguridad de la IA |
| Hotfix: `NameError: logger` en el arranque (TZ auto) | 🧪 | Arrancar con display_timezone=auto ya no revienta |
| Fix: `/cabinets/{id}/snapshot` llamaba a `_merged(db)` sin scope | 🧪 | Endpoint corregido (pasa el scope del actor) |
| Fix: dimming manual "volvía al % anterior" sin broker MQTT | 🧪 | `try_publish` best-effort: el comando se registra aunque no haya broker (antes daba 503) |
| Fase de circuito: quitada "III"; selector solo L1/L2/L3 + migración | 🧪 | Crear/editar circuito; circuitos viejos con "III" pasan a L1/L2/L3 por número al arrancar |
| Fix: nombre de circuito duplicado ("Circuito 1 · Circuito 1") | 🧪 | Helper `circuitLabel`; seed deja el nombre vacío (opcional) |
| **Iconos del menú** unificados a emoji (como Hydra) | 🧪 | Sidebar: 🗺️🗄️💡🔗🎛️🚨📋🛡️🏙️🔑 (antes símbolos que salían como cajas) |
| Fix: fondo blanco del selector "10/25 por página" (`--fg` no existía) | 🧪 | Definida `--fg`; `<option>` tematizados oscuros en todos los selects |
| **🔒 XSS: escape de datos en innerHTML** (`esc()` + `cellHtml`) | 🧪 | Nombres de CM/circuito/luminaria, User-Agent, auditoría, etc. ya no inyectan HTML. Quita el agujero P0 que detectó la auditoría |
| Fix: ficha de luminaria mostraba "en línea" con CM caído (`_online`) | 🧪 | Abierta desde Luminarias usa `online` de /topology |
| Fix: en la ficha, un campo con valor 0 mostraba "—" | 🧪 | `cell()` distingue 0 de vacío |
| **🔒 CSP estricta** (script-src sin `'unsafe-inline'`) + lista de orígenes | 🧪 | Cabecera `Content-Security-Policy` en cada respuesta; `object-src 'none'`, `frame-ancestors 'self'`. Test de regresión |
| **Iconos de ayuda (?)** estilo Hydra (componente reutilizable) | 🧪 | `helpIcon(tip)` — tooltip CSS, sin frases ocupando sitio. Aplicado en herramientas del mapa, modo del Control, perfil de calle y Nominal del circuito |
| **Menú reordenado** por uso (Operación → Infraestructura → Administración) | 🧪 | Inicio · Cuadros · Alarmas · Control · Topología · Luminarias · Proyectos · Permisos · Seguridad · Auditoría |
| Fix menor: default del select legacy a "visualizador" (era "novato") | 🧪 | Alta de usuario por la tabla legacy ya no cae al 1er rango del catálogo |
| **Topes de tarifa POR PROYECTO** (P1/P2/P3 + floor) | 🧪 | `GET/PUT /projects/{id}/tariff` (owner edita, director lee). `NULL = usa global`. Motor IA y `cost_aware_level` aceptan `caps` por proyecto |
| **UI de tarifa por proyecto** (botón "💶 Tarifa" en Proyectos) | 🧪 | Modal con los 4 topes; placeholder = valor global, vacío = "usar global". Owner edita, resto lee. Cada campo con su `?` |
| **Toggle "recortar por tarifa" por proyecto** (None/Sí/No) | 🧪 | Una avenida noble se puede marcar "No recortar nunca por precio". El modo IA respeta `use_tariff` por proyecto |
| **Región/comunidad por proyecto** + asignar zonas enteras (N:N) | 🧪 | Etiqueta `región` por ciudad; en Permisos las casillas se agrupan por región y se marca una comunidad entera de golpe (SICE: C.Valenciana+Murcia). No toca el aislamiento (sigue por `project_id`). **Texto libre → vale para cualquier país (UE/mundo)** |
| **Exportar CSV** (Luminarias + Auditoría + Cuadros) | 🧪 | Botón "⬇ CSV" → descarga client-side con BOM (Excel abre acentos bien). Sin backend ni auth en URL |
| **Apagar emergencia** (recuerda y restaura el modo previo) | 🧪 | `Cabinet.pre_emergency_mode` + `POST /emergency/clear` + `GET /emergency/status`. Botón verde en el menú de usuario aparece solo si hay emergencia activa. Idempotente. Test cubre el ciclo completo |
| **Búsqueda global (Ctrl+K)** en el topbar | 🧪 | Busca instantánea sobre cache (sin peticiones extra): cuadros, luminarias, calles, circuitos, proyectos, secciones del menú. Flechas + Enter, "/" también abre |
| Limpieza: `.fs-11/12/13/14` (utilitarias) — extraídos ~29 styles inline | 🧪 | Reemplaza `class="..." style="font-size:NNpx"` por `class="... fs-NN"`. Mejora de mantenibilidad sin riesgo |
| **🔒 Fix fuga multi-tenant: topología, circuitos, luminarias, alarmas** | 🧪 | Auditoría 15-jun: estos endpoints NO filtraban por proyecto → un técnico veía/editaba los de otras ciudades. Ahora aplican `cabinet_codes_in_scope`/`ensure_visible`. Tests de regresión |
| **🔒 Fix: desvincular dispositivo exigía ver el cuadro** | 🧪 | `DELETE /devices/{id}` no comprobaba scope; ahora `ensure_visible` del cuadro asociado |
| **🔒 Fix anti-escalado en cambio de rango** | 🧪 | `POST /users/{id}/rank` no exigía rango inferior; dos admin_proyecto podían degradarse. Añadido `_ensure_manageable` + test |
| **🔒 XSS: escapados 3 focos** (topo-card, rangos/permisos, dock de eventos) | 🧪 | `esc()`/`safeColor()` en nombre/zona de CM, label/descr de rango, label/sub del dock |
| Emergencia: afecta a TODOS los cuadros del scope (no solo los online) | 🧪 | En un corte real los cuadros están offline; ahora se fuerzan igual desde BD |
| **Precio de la luz en tiempo real** (proveedor REE, `GET /tariff/price`) | 🧪 | `services/price.py` enchufable; off por defecto; cae a tramos fijos si no hay internet. Parser tolerante + caché. 4 tests con mock. **Falta**: cablearlo al dimming (opt-in, contigo) y verificar la API en vivo |
| **Alarmas en español** (tipo + severidad + mensajes del motor) | 🧪 | Menú → Alarmas: `ALARM_LABELS`/`SEVERITY_LABELS`; las 5 alarmas eléctricas del backend traducidas |
| **Auditoría en español** (códigos de acción → texto) | 🧪 | `ACTION_LABELS` traduce `cabinet.create`→"Cuadro creado", etc. Código crudo en el `title` al pasar el ratón |
| Fix: el reloj usa la zona horaria desde el **primer render** (`await loadInfo`) | 🧪 | En Canarias ya no parpadea un instante en hora de Madrid al entrar |
| **Saneador `safeColor()`** en colores del backend (pines, tablas, fichas) | 🧪 | Un color no-hex cae a un default seguro; defensa en profundidad sobre la CSP |
| Limpieza: tabla legacy de Usuarios → redirige a **Permisos** | 🧪 | `#usuarios` lleva a la sección real; −80 líneas y un punto menos de XSS |
| **Logo fénix rojo** (menú + login + favicon) + agrandado dentro del chip | 🧪 | `frontend/static/phoenix-icon.png` (PNG 256px, transparente). Respaldo a la llama si falta |
| **🔒 Import/export sólo ingeniero+** (permiso `data:transfer`) | 🧪 | Operario, técnico y supervisor ya no ven los botones ⬇ CSV (cuadros, luminarias, auditoría) ni ⬆ Importar. Backend bloquea `/lightpoints/import` con 403. Una instalación vieja recibe el permiso en `ingeniero` y `admin_proyecto` **una sola vez** (corregido el 23-dic: antes cada reinicio devolvía a esos rangos cualquier permiso que se les hubiera quitado). Tests: gate (403/200) + reparto |
| **Backup / restaurar un CM completo en JSON** (conjunto) | 🧪 | Topología → abrir el CM → pestaña Cuadro: "⬇ Backup JSON" descarga cuadro + circuitos + luminarias en un archivo; "⬆ Restaurar JSON" hace **UPSERT** (nunca borra lo no listado). El JSON sirve también como **plantilla**: lo puedes restaurar en otro CM. `GET/POST /cabinets/{code}/backup|restore` gateados por `data:transfer`. Versión de esquema en el archivo + rechazo 422 si llega una futura. 3 tests (roundtrip, gate 403, esquema futuro) |
| **Emergencia por CM + modal de confirmación con lista** | 🧪 | El botón "🚨 Emergencia" (y su contraparte "✓ Apagar emergencia") ya no abren un `confirm()` con solo el contador: ahora abren un modal con la **lista de cuadros afectados** y checkboxes para destildar los que no quieras forzar. Si están todos marcados, se manda como antes (todo el scope); con selección parcial, body `{cabinet_codes:[…]}`. Backend valida intersección con la tenencia (no se puede saltar el scope listando códigos de otra ciudad). Test del scope parcial nuevo |
| **🔒 AUDITORÍA 23-dic · Saltarse patrón y 2FA** | 🧪 | El reto que se recibe tras la contraseña valía como sesión completa: con él se borraban el patrón y el 2FA. Ahora solo sirve para seguir el login |
| **🔒 XSS: robo de sesión desde nombres, fases, emails…** | 🧪 | Reproducido en navegador en Luminarias, Topología y Permisos; ya no ejecuta en ninguna. CSP limitada a los ficheros exactos de Leaflet y QR + huella de integridad en Leaflet |
| **🔒 Permisos: no puedes conceder lo que no tienes** ni tocar a un igual/superior | 🧪 | `/users/{id}/permissions`, `/promote` y la ficha no lo comprobaban |
| **🔒 Auditoría por ciudad** | 🧪 | Un director veía el historial (y las IPs) de todas las ciudades. Ahora solo lo hecho sobre sus cuadros o por su gente |
| **🔒 Luminaria solo en circuitos de su cuadro** | 🧪 | Se podía enganchar a un circuito de otra ciudad y falsear su potencia nominal |
| **🔒 Asedio y baneo por IP** | 🧪 | Un director podía apagar el asedio desde la lista de baneos, y cualquiera esquivaba ambos falseando `X-Forwarded-For`. Con proxy en otra máquina: `PHOENIX_TRUSTED_PROXIES` |
| **🔒 MQTT: un cuadro no suplanta a otro** ni tumba la escucha | 🧪 | Manda el topic, no el cuerpo. Un mensaje basura en `/status` dejaba a Phoenix sordo a todos los cuadros |
| **Fix: 16 paneles abiertos colgaban la API** | 🧪 | Cada panel retenía una conexión de BD. Además se revalida al usuario cada 60 s |
| **Fix: el patrón se enviaba a medias** (login y desbloqueo) | 🧪 | Cada punto a partir del 4º era un intento fallido: con el bloqueo activo, patrones largos bloqueaban la cuenta. Ahora se envía al soltar |
| **🔒 Entradas**: tamaño máximo (10 MB), NaN/Infinito, coordenadas imposibles, backup validado entero, fórmulas en CSV | 🧪 | Una farola con potencia infinita dejaba `/topology` en error para toda la ciudad |
| **🔒 Arranque en producción** | 🧪 | Además del secreto por defecto, rechaza secretos cortos y la cuenta demo con su contraseña pública |
| **🔒 Librerías actualizadas** (FastAPI, Starlette, multipart, cryptography…) | 🧪 | De 46 avisos de `pip-audit` a 0. Probado en Python 3.11 y 3.13 |
| **🔒 Quitar PIN, patrón o 2FA pide la credencial actual** | 🧪 | Menú de usuario → Mi PIN / Mi patrón / Mi 2FA. También regenerar las claves de recuperación. Los fallos cuentan para el bloqueo de cuenta |
| **🔒 Cambiar la contraseña cierra las demás sesiones** | 🧪 | Con dos equipos dentro, cámbiala en uno: el otro sale en su siguiente acción (como mucho 1 min si está quieto). Igual cuando un admin resetea la de otro |
| **Mi contraseña** (ventana nueva en el menú de usuario) | 🧪 | El servidor ya lo permitía, pero el panel no tenía botón |
| Fix: equivocarse en el PIN/patrón actual cerraba la sesión | 🧪 | Ahora solo avisa del error |

### 📋 Pendiente — todo lo que queda (X)
Lista única de lo que falta. Al cerrarse, un bloque sube a **✅ Hecho** (🧪)
y luego a **🔵** con tu visto bueno. Es la única lista que hay que mirar.

**🔴 Investigar si reaparece**
- **Rectángulo negro en el mapa** (zoom concreto, no a otros niveles). No se
  vio nada en el código que lo dibuje → probable **tile de OSM fallido**.
  Si vuelve a salir fijo en el mismo sitio, Faro lo mira a fondo.
- Si tu BD tiene **a la vez** `admin` (viejo) y `phoenix`: la migración no
  toca nada (hay phoenix). Borra el `admin` sobrante a mano desde Permisos →
  Usuarios, o arranca con `phoenix.db` limpio.

**🟡 Prioritario**
| Bloque | Qué falta / por qué |
|---|---|
| Token JWT → cookie `HttpOnly` | hoy un XSS roba el token de `localStorage`. **⏸️ contigo delante**: toca el login y añade CSRF; no se hace a ciegas |
| Token del WebSocket fuera de la URL | acaba en logs → ticket efímero. **⏸️ contigo delante**: toca el login del WS, hay que probarlo en navegador |
| Completar datos legales `LICENSE`/`EULA` | Angel Eduardo ✓ · Kumiho ✓; **faltan contacto, localidad de jurisdicción y forma jurídica** (S.L.…) — los pones tú |
| Licencia: modo de enforcement (suave/intermedio/duro) | **decidido: suave por ahora**; al activar, preferible **intermedio** (periodo de gracia). Cambiarlo es trivial |
| Tarifa: horario por proyecto (no solo topes) | hoy 2.0TD fijo; los topes ya son por proyecto. Pendiente que las franjas P1/P2/P3 también lo sean (clientes en 3.0TD/6.1TD) |
| MQTT en producción: aplicar `infra/mosquitto.prod.conf` | el ejemplo endurecido ✓; falta desplegarlo con certs reales (no toca al demo) |
| Pegar `docs/HYDRA-SECURITY-NOTES.md` en la sesión de Hydra | y aplicar su checklist allí |
| ESIOS/REE — **cablear el precio real al dimming** | el proveedor + `/tariff/price` ya están (🧪); falta que el modo IA use el precio real (opt-in, contigo) y validar la API en vivo en un server con internet |

**🟢 No urgente**
| Bloque | Qué falta / por qué |
|---|---|
| Pulir el auto-dimming real con override | el modo **IA/Programa** ya manda el nivel desde el bus; falta afinar la transición manual↔auto en pantalla y validar niveles contigo |
| **Empaquetar `.exe`** (PyInstaller) cuando saquemos versión "para entregar" | un comando → `Phoenix.exe` portátil (Python embebido). NO ahora: se hornea por versión, no se desarrolla sobre él |
| **Dimming adaptativo por uso de la calle** (idea del capitán) | (a) perfil de uso por punto/cuadro *offline*: calles tranquilas más bajas, vías principales más altas; (b) dinámico por evento (presencia/tráfico→sube, accidente→máx) vía bus Smartcity/Argus. Une #4 + #6 + V2 |
| Mover lógica crítica al servidor (modelo híbrido) | la protección anti-ingeniería-inversa real |
| **Multi-proyecto FASE 2**: jerarquía zona→ciudad | regiones que agrupan ciudades (director asignado a "Levante" ve todas sus ciudades sin marcarlas una a una). Hoy se cubre marcando varias; esto es la elegancia para zonas grandes |
| PBKDF2 → Argon2id | mejora del hashing. **⏸️ contigo**: migra credenciales + dependencia nativa nueva; con doble-formato de verificación |
| Cifrar `totp_secret` en BD | hoy se guarda en claro (toca el 2FA; lo hago con backward-compat cuando digas) |
| SQLite → Postgres + Alembic | para producción de verdad (**infra**: Postgres no disponible aquí) |
| Limpiar `style="..."` inline → clases CSS | para poder endurecer `style-src` en la CSP (hoy lleva `'unsafe-inline'` por los ~226 estilos inline). El XSS de `innerHTML` ya está tapado con `esc()` |
| Fases lunares offline · AEMET | marginales (detalle en *Integraciones*) |

**👁️ Pendiente de TU verificación visual**
- Toda la tabla de **V1 — Base operativa** (arriba) y lo **✅ Hecho** de V1.R1:
  están 🧪 (Faro OK), faltan tus ojos para pasar a 🔵.

**⚪ Aparcado (no hacer salvo que cambie la decisión)**
- Telemetría de fotocélula → vamos **sin sensor** (encendido astronómico `sun.py`).
- **V2 · Ecosistema Smartcity** y su bus MQTT → es salto de versión, va más adelante.

### Integraciones externas candidatas (curado por Faro)
Criterio: que aporte valor REAL al alumbrado y no meta dependencias
frágiles. Lo offline siempre gana a lo que necesita internet.

| Integración | Estado | Por qué |
|---|---|---|
| **Tarifa eléctrica por tramos (P1/P2/P3) offline** | 🔵 | **Hecho** (`tariff.py` + `/tariff` + dimming coste-consciente) |
| **ESIOS/REE — precio kWh en tiempo real (España)** | 🟡 | Dimming inteligente por coste real (valle 100% / pico 80%). Gratis con registro. La única API externa que cambia la cara a Phoenix |
| **Bus Smartcity-1 (MQTT compartido Phoenix/Hydra/Argus/Osiris)** | 🟡 | Ver sección dedicada abajo |
| **Telemetría de fotocélula (sensor lux) en el CM** | ⚪ | Descartada de momento: el capitán va **sin fotocélula** (encendido astronómico con `sun.py`). Solo si se quiere validación cruzada |
| **Fases lunares offline** | 🟢 | Astronomía pura, junto a `sun.py`. Ajustaría el margen de encendido. Coste cero, valor marginal |
| **AEMET (meteo oficial España, clave gratis)** | 🟢 | El clima per se aporta poco al alumbrado; solo si surge un caso claro |

**Descartadas (humo — no volver a proponer):**
- APIs de "IA" genéricas → dependencia sin valor claro.
- Google Maps / Geocoding de pago → **ya cubierto** por Leaflet + OSM +
  Nominatim (geocoding inverso ya implementado en `reverseGeocode`).
- Open-Meteo / clima genérico → para alumbrado no aporta lo suficiente,
  y en red OT aislada ni siquiera llegaría.

---

## V2 — Ecosistema Smartcity-1 · 🌆 la visión "alma común"

> Salto de **versión** (no revisión): Phoenix deja de ser una plataforma
> aislada y pasa a ser un **nodo** que habla con los demás verticales.

Nueve verticales, **un solo bus de eventos**. Cada producto es
autónomo (se puede vender solo), pero cuando coinciden en el mismo
despliegue municipal se enteran de lo que hacen los demás y reaccionan.
**Contrato técnico completo en `docs/SMARTCITY-BUS.md`.**

| Producto | Vertical | Estado |
|---|---|---|
| **Phoenix** 🔥 | Alumbrado / Lighting | Vivo (este repo) |
| **Hydra** 🐍 | Tráfico / Semáforos | Vivo (otra sesión) |
| **Argus** 👁️ | Vigilancia / Visión | Idea |
| **Osiris** ♻️ | Basura / Residuos | Idea |
| **Cernunnos** 🌿 | Medioambiente | Idea |
| **Athena** 🦉 | Formación | Idea |
| **Vulcan** ⚒️ | Hardware | Idea |
| **Atlas** 🗺️ | Infraestructura | Idea |
| **Orion** 🏹 | Control (panel único, orquesta todo) | Idea |

### Cómo se hablan (patrón correcto)
Un **broker MQTT compartido** con namespace `smartcity/eventos/...`.
Cada producto **publica lo que pasa** sin saber quién escucha, y **se
suscribe** a lo que le interesa sin saber quién publica. Acoplas
mensajes, no código.

```
Argus ve obstáculo/basura → publica smartcity/eventos/obstaculo
     ├─→ Phoenix sube dimming en la zona (seguridad)
     ├─→ Osiris crea tarea para el operario (limpieza)
     └─→ Hydra ámbar intermitente si es en un cruce

Hydra detecta accidente → publica smartcity/eventos/accidente
     ├─→ Phoenix all-on alrededor (visibilidad para emergencias)
     └─→ Argus enfoca y graba las cámaras cercanas

Phoenix detecta fallo eléctrico → publica smartcity/eventos/fallo_red
     └─→ Hydra ámbar intermitente en los cruces afectados (fail-safe)
```

### Por qué esto es importante
Esto **no** es un capricho técnico: es lo que diferencia un producto
profesional ("plataforma Smartcity") de cuatro programas sueltos.
Es lo que venden ETRA, SICE o Telefónica como Smartcity Platform.
Y el coste de hacerlo bien desde el día 1 es **bajo**, porque solo
hay que definir un contrato de eventos JSON acordado.

### Orden recomendado (anti-dispersión)
🚨 **Construir las 4 cosas a la vez = pozo eterno sin producto.**

1. 🔵 **Phoenix V1 + V1.R1 completos** primero — terminar 🔴 y 🟡.
2. 🟡 **Definir contrato "Smartcity-1"** — doc corto con topics + JSON.
3. 🟡 **Hydra ↔ Phoenix se hablan** — primera prueba real del bus.
4. 🟢 **Argus** después — videovigilancia es un mundo (visión + RGPD).
5. 🟢 **Osiris** al final — logística + rutas.

Cada paso deja **algo vendible** antes de pasar al siguiente.

---

## Plantilla para próximas versiones / revisiones

```
## V{n} — {título}  ·  {estado}         ← salto grande (versión)
## V{n}.R{m} — {título}  ·  {estado}    ← mejora/endurecimiento (revisión)
## V{n}.R{m}.P{k} — {título}  ·  {estado} ← solo arreglo (parche)
Fecha · resumen.
| Bloque | Estado | Qué probar |
```
