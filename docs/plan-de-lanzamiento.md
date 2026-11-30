# Plan de lanzamiento de Avizum (paso a paso)

Este es el guion para llevar Avizum de "funciona en mi máquina" a "está en internet, se despliega solo y cualquiera
puede probarlo". Se sigue en orden. Cada paso dice **quién** lo hace, **dónde**, **cómo**, **cómo saber que quedó bien**
y **qué hacer si falla**. La referencia técnica detallada de cada pieza vive en [`deployment.md`](deployment.md); este
documento es el orden de trabajo.

> **Cómo usarlo.** Marca las casillas conforme avances. Si te atoras, copia el número del paso (por ejemplo "paso 5.4")
> y lo que ves en pantalla, sin pegar contraseñas ni claves.

---

## 0. Qué es CD y cómo queda todo conectado

- **CI** (integración continua): cada vez que subes código, GitHub corre las pruebas solo. Ya existe
  (`.github/workflows/ci.yml`: 510 pruebas de backend, 304 de frontend, build, auditoría de dependencias, Semgrep).
- **CD** (despliegue continuo): cuando el código pasa las pruebas y llega a `main`, **se publica solo**. Nadie sube
  archivos ni corre comandos a mano. Así lo que está en internet siempre es una versión que pasó las pruebas.

```
 rama de trabajo ──► Pull Request ──► CI (pruebas) ──verde──► merge a main
                                                                  │
                      ┌───────────────────────────────────────────┤
                      ▼                                           ▼
        Render (backend, Docker)                    Cloudflare Pages (frontend)
        1. espera CI verde (checksPass)             1. npm run build
        2. construye la imagen                      2. publica en la red global
        3. migra la base (preDeployCommand)
        4. arranca y comprueba /health
        5. si algo falla, la versión anterior sigue viva

   Cada día, solo: backup cifrado de la BD (GitHub Actions) y vigilancia de fuentes oficiales
```

**Lo que hace que el CD sea seguro** es que `main` esté protegida: nadie (ni tú) puede meter código que no pasó
las pruebas. Eso se configura en el paso 2.

### Piezas y quién las pone

| Pieza | Servicio | Costo aproximado (verifícalo antes de pagar) |
|---|---|---|
| Código y CI | GitHub (repo público) | gratis |
| Backend (FastAPI en Docker) | Render, plan **Starter** (el plan gratis no permite migraciones automáticas y se duerme) | ~US$7 al mes |
| Base de datos (PostgreSQL + pgvector) | Neon | plan gratis alcanza para <10 usuarios |
| Frontend (React) | Cloudflare Pages | gratis |
| Dominio y DNS | Cloudflare Registrar (o el registrador que prefieras) | ~US$10 a 15 al año para `.com` |
| Correo (verificación, restablecer contraseña) | Resend | plan gratis alcanza |
| Errores | Sentry (opcional) | plan gratis |
| IA (embeddings y chat) | OpenAI | uso: ~US$0.005 por pregunta; tú pones el tope |

---

## Fase 1. Decisiones previas (10 minutos, sin gastar nada)

- [ ] **1.1 Nombre del dominio.** Elige uno corto y fácil de decir. Ejemplos: `avizum.com`, `getavizum.com`,
  `avizum.app`. Revisa disponibilidad en el registrador. (Un `.mx` suele costar más y no todos los registradores lo
  venden; si te importa, verifica precio y requisitos.)
- [ ] **1.2 Subdominios.** Convención de este plan (cámbialos por los tuyos):
  - Web: `https://tudominio.com`
  - API: `https://api.tudominio.com`
  - Correo saliente: `no-reply@tudominio.com`
- [ ] **1.3 Tope de gasto de OpenAI.** Entra a platform.openai.com, *Settings → Limits*, y pon un límite mensual y una
  alerta (por ejemplo US$10 de tope y alerta a US$5). Es el seguro contra abuso.
- [ ] **1.4 Contraseñas.** Ten a la mano un gestor de contraseñas (Bitwarden, 1Password, el de tu navegador). Todo lo
  que se genere en los pasos siguientes se guarda ahí, **nunca en un archivo del repo ni en un chat**.

---

## Fase 2. GitHub: dejar el repo listo para CD

Todo esto es en el navegador, en tu repositorio (`github.com/AlexisVences/avizum`).

- [x] **2.1 Subir los commits pendientes.** En tu terminal: `git push` desde la rama `finaltouches`.
- [x] **2.2 Esperar el CI en verde.** En el PR de `finaltouches` hacia `main`, los jobs `backend`, `frontend`, `audit`
  y `semgrep` deben quedar en verde. Si `backend` falla, **no mergees**: dime el error.
- [x] **2.3 Mergear el PR a `main`.** Botón *Merge pull request*. Esto lleva a `main`: el workflow de backups ya sin
  falsos fallos, `render.yaml`, la limpieza de código muerto y este plan.
- [x] **2.4 Proteger `main`.** *Settings → Branches → Add branch ruleset* (o *Add classic branch protection rule*):
  - Branch name pattern: `main`
  - Activar *Require a pull request before merging*
  - Activar *Require status checks to pass* y marcar `backend` y `frontend`
  - Activar *Block force pushes*
  - Dejar *Require approvals* en 0 (trabajas solo)
  - **Verificación:** intenta `git push origin main` desde tu terminal con un commit nuevo: debe rechazarlo.
- [x] **2.5 Dependabot.** Hay 3 PRs viejos (`#18`, `#31`, `#32`). Ciérralos sin mergear: ahora Dependabot agrupa las
  acciones en un solo PR mensual y volverá a proponerlos juntos.
- [x] **2.6 Cerrar Issues de fuentes** `#36` y `#37` (Código Fiscal) si ya reindexaste esa fuente.

---

## Fase 3. Cuentas y dominio

Crea todas con **tu GitHub** (botón "Continue with GitHub") para no manejar contraseñas nuevas.

- [ ] **3.1 Cloudflare** (cloudflare.com). Crea la cuenta y activa autenticación en dos pasos.
- [ ] **3.2 Comprar el dominio.** En Cloudflare: *Domain Registration → Register Domains*. Así el DNS queda en el mismo
  panel y no hay que delegar nada. (Si lo compras en otro lado, agrégalo en Cloudflare con *Add a site* y cambia los
  nameservers en tu registrador; la propagación puede tardar de minutos a horas.)
- [ ] **3.3 Neon** (neon.tech). Cuenta nueva con tu GitHub. Esta es la cuenta de **producción**; no tiene relación con
  el prototipo viejo.
- [ ] **3.4 Render** (render.com). Cuenta con tu GitHub; en *Account Settings → Billing* agrega tarjeta (el plan
  Starter es de pago).
- [ ] **3.5 Resend** (resend.com). Cuenta con tu GitHub.
- [ ] **3.6 Sentry** (sentry.io), *opcional*. Cuenta con tu GitHub, crea un proyecto **FastAPI/Python** y copia el DSN
  (es una URL; guárdala).
- [ ] **3.7 Autenticación en dos pasos** en GitHub, Cloudflare, Neon, Render y OpenAI. Son las llaves de todo el
  proyecto.

---

## Fase 4. Base de datos en Neon

- [ ] **4.1 Crear el proyecto.** *New project*: nombre `avizum`, versión de Postgres la más reciente que ofrezca
  (anótala: es `PG_MAJOR`, la usa el backup), región **AWS US West 2 (Oregon)** para que coincida con Render
  (`render.yaml` usa `oregon`; si eliges otra región en Neon, avísame y cambiamos la de Render).
- [ ] **4.2 Cadena de conexión directa.** En el panel del proyecto, *Connect* → desactiva el interruptor
  **Connection pooling** (que el host **no** tenga `-pooler`). Copia la cadena. Se ve así:
  `postgresql://USUARIO:CONTRASENA@ep-xxxx.us-west-2.aws.neon.tech/neondb?sslmode=require`
- [ ] **4.3 Convertirla al formato de la app.** Añade `+psycopg` justo después de `postgresql`:
  `postgresql+psycopg://USUARIO:CONTRASENA@ep-xxxx....neon.tech/neondb?sslmode=require`
  Guárdala en tu gestor de contraseñas como **"Avizum DATABASE_URL (producción)"**.
- [ ] **4.4 Nota de seguridad.** Esa cadena es una llave de la base. Solo va en (a) el panel de Render y (b) tu
  terminal cuando cargues los datos. Nunca en un archivo del repo. El repo es público y ya tuvimos una fuga así.
- [ ] **4.5 Las extensiones** (`vector`, `pg_trgm`, `unaccent`) las crean las migraciones solas; no hagas nada.

---

## Fase 5. Backend en Render (aquí queda activado el CD del backend)

- [ ] **5.1 Crear el servicio desde el Blueprint.** En Render: *New + → Blueprint* → conecta tu repo `avizum`, rama
  `main`. Render lee `render.yaml` y te muestra el servicio `avizum-api` (plan Starter, Oregon).
- [ ] **5.2 Rellenar los secretos** que te pide (los que en `render.yaml` dicen `sync: false`). Solo se piden esta vez:

  | Variable | Qué poner |
  |---|---|
  | `DATABASE_URL` | la cadena del paso 4.3 |
  | `CORS_ORIGINS` | `https://tudominio.com` (sin barra final) |
  | `FRONTEND_URL` | `https://tudominio.com` (sin barra final) |
  | `OPENAI_API_KEY` | tu clave de OpenAI (platform.openai.com → API keys → *Create new*) |
  | `RESEND_API_KEY` | déjala **vacía** por ahora (se llena en la Fase 8) |
  | `MAIL_FROM` | `Avizum <no-reply@tudominio.com>` |
  | `GOOGLE_CLIENT_ID` | vacía por ahora (Fase 9) |
  | `SENTRY_DSN` | el DSN del paso 3.6, o vacío |

  `JWT_SECRET_KEY` lo genera Render solo. No tienes que escribir nada.
- [ ] **5.3 Lanzar el primer despliegue.** Render construye la imagen Docker (unos minutos), corre
  `scripts/predeploy.sh` (aplica las 16 migraciones a Neon) y arranca. Mira la pestaña **Logs**.
  - **Éxito:** dice *Your service is live* y el log no contiene `Unsafe production configuration`.
  - **Si falla con `Unsafe production configuration`:** el log dice qué variable está mal (JWT corto, `localhost` en
    CORS, o `MAIL_FROM` con `example.com`). Corrígela en *Environment* y redespliega.
  - **Si falla con `permission denied to create extension`:** usaste un rol sin permiso; usa la cadena del rol
    propietario de Neon (la que trae por defecto).
- [ ] **5.4 Probar con la URL provisional de Render** (algo como `https://avizum-api.onrender.com`):
  `curl https://avizum-api.onrender.com/api/v1/health` → `{"status":"ok"}`
  `curl https://avizum-api.onrender.com/api/v1/health/ready` → `{"status":"ready"}` (esta prueba la base).
- [ ] **5.5 Dominio de la API.** En el servicio: *Settings → Custom Domains → Add* `api.tudominio.com`. Render te da
  un valor CNAME; en Cloudflare, *DNS → Add record* tipo `CNAME`, nombre `api`, ese valor, **proxy desactivado (nube
  gris)**. Espera a que Render marque el dominio como verificado y emita el certificado.
  - **Verificación:** `curl https://api.tudominio.com/api/v1/health` responde `ok`.
- [ ] **5.6 Confirmar el CD.** En *Settings → Build & Deploy*, comprueba que **Auto-Deploy** diga *After CI checks
  pass*. A partir de aquí, cada merge a `main` con CI verde redespliega solo.

---

## Fase 6. Datos iniciales (se hace desde tu computadora)

La base de producción nace **vacía**: hay que cargar fuentes legales, el índice de búsqueda, las sanciones verificadas
y los agentes autorizados. Es una sola vez (después las reformas se reindexan a mano, ver `deployment.md` §7).

> **Tamaño y costo:** tu base local tiene 32 fuentes vigentes, ~3,500 fragmentos y 1,287 agentes. Vectorizar eso con
> OpenAI cuesta del orden de centavos (menos de un dólar casi con seguridad; revisa tu panel de OpenAI después).

- [ ] **6.1 Aviso:** estos comandos **escriben** en la base a la que apunte `DATABASE_URL`. Aquí la base está vacía,
  así que no hace falta respaldo previo, pero confirma dos veces el destino (paso 6.3) antes de correrlos.
- [ ] **6.2 Terminal NUEVA**, sin guardar historial (empieza el comando con un espacio, o `set +o history`):

  ```bash
  cd backend
  uv sync --group dev --group ingest
  export DATABASE_URL='postgresql+psycopg://...(la de Neon, paso 4.3)...'
  export OPENAI_API_KEY='...'
  ```
- [ ] **6.3 Comprobar que apunta a producción y no a tu base local:**
  `uv run python -c "from app.core.config import get_settings as g; print(g().database_url.split('@')[-1])"`
  Debe imprimir el host de Neon (`ep-...neon.tech/...`), **no** `localhost`.
- [ ] **6.4 Cargar todo, en este orden:**

  ```bash
  uv run alembic upgrade head                 # no hace nada si Render ya migró
  uv run python -m scripts.fetch_sources      # descarga y registra las fuentes oficiales
  uv run python -m scripts.ingest_sources     # parte, vectoriza y guarda; también carga las sanciones verificadas
  uv run python -m scripts.import_agents      # 1,287 agentes autorizados (717 vía pública + 570 sistemas tecnológicos)
  uv run python -m scripts.sanctions status   # esperado: 250 verified, 0 pending
  ```
- [ ] **6.5 Limpiar:** `unset DATABASE_URL OPENAI_API_KEY` y cierra esa terminal.
- [ ] **6.6 Verificación en Neon:** en su *SQL Editor* ejecuta
  `select count(*) from legal_chunks;` (≈3,500), `select count(*) from authorized_agents;` (1,287).

---

## Fase 7. Frontend en Cloudflare Pages (aquí queda activado el CD del frontend)

- [ ] **7.1 Ajustar `frontend/public/_headers`** (esto es un cambio de código, dímelo y lo hago yo): reemplazar
  `https://api.example.org` por `https://api.tudominio.com` en la línea de `connect-src`. Va por PR a `main`.
- [ ] **7.2 Crear el proyecto.** Cloudflare → *Workers & Pages → Create → Pages → Connect to Git* → tu repo `avizum`.
  (Si la interfaz solo te ofrece Workers, busca la opción **Pages / Connect to Git**; si ya no existe, dímelo y lo
  adaptamos.)
- [ ] **7.3 Ajustes de build:**
  - Production branch: `main`
  - Root directory: `frontend`
  - Build command: `CI=false npm run build`
  - Build output directory: `build`
- [ ] **7.4 Variables de entorno de build** (son públicas; se incrustan en el JavaScript, no pongas secretos):
  - `NODE_VERSION` = `24`
  - `REACT_APP_API_URL` = `https://api.tudominio.com/api/v1`
  - `REACT_APP_GOOGLE_CLIENT_ID` = vacío por ahora (Fase 9)
- [ ] **7.5 Primer build.** Cloudflare compila y te da una URL tipo `avizum.pages.dev`. Ábrela: debe cargar la página
  de inicio. (El login aún no funciona hasta el paso 7.7; es normal.)
- [ ] **7.6 Dominio.** En el proyecto de Pages: *Custom domains → Set up a domain* → `tudominio.com`. Cloudflare crea el
  DNS solo porque el dominio ya está ahí.
- [ ] **7.7 Comprobar que frontend y backend se hablan:** abre `https://tudominio.com`, intenta registrarte. Si la consola
  del navegador (F12) muestra un error de CORS, `CORS_ORIGINS` en Render no coincide **exactamente** con
  `https://tudominio.com` (sin barra final, con `https`).
- [ ] **7.8 Confirmar el CD.** Cada merge a `main` redespliega el frontend; cada Pull Request genera una vista previa en
  una URL temporal (útil para enseñar cambios).

---

## Fase 8. Correo con Resend

El correo es lo que permite verificar cuentas y recuperar contraseñas. Sin esto, no abras al público.

- [ ] **8.1 Agregar el dominio.** Resend → *Domains → Add Domain* → `tudominio.com` (o un subdominio `mail`).
- [ ] **8.2 Crear los registros DNS** que Resend te muestra (SPF y DKIM) en Cloudflare, *DNS → Add record*, copiando
  tipo, nombre y valor **exactos**, con el proxy **desactivado (nube gris)**.
- [ ] **8.3 DMARC** (registro TXT): nombre `_dmarc`, valor
  `v=DMARC1; p=none; rua=mailto:dmarc@tudominio.com`.
- [ ] **8.4 Verificar.** Botón *Verify* en Resend (de minutos a unas horas). Espera el estado **Verified**.
- [ ] **8.5 Crear la clave.** *API Keys → Create API Key*, permiso **solo envío**, restringida a ese dominio. Guárdala
  en tu gestor.
- [ ] **8.6 Ponerla en Render:** servicio → *Environment* → `RESEND_API_KEY` = la clave. Guarda y deja que redespliegue.
- [ ] **8.7 Prueba real:** regístrate en `https://tudominio.com` con un correo tuyo. Debe llegar el correo de
  verificación (revisa spam). Si llega y el enlace verifica la cuenta, pasa al siguiente paso.
- [ ] **8.8 Activar el candado:** en Render, `REQUIRE_VERIFIED_EMAIL` = `true`. Desde ahora nadie usa el chat sin
  verificar su correo (esto frena cuentas falsas que gastarían tu cuota de OpenAI).

---

## Fase 9. Google Sign-In (opcional, pero se ve profesional)

- [ ] **9.1** console.cloud.google.com → proyecto nuevo → *APIs & Services → Credentials → Create credentials → OAuth
  client ID → Web application*.
- [ ] **9.2 Orígenes autorizados de JavaScript:** `https://tudominio.com` (y `http://localhost:3000` si quieres seguir
  probando en local).
- [ ] **9.3** Copia el **Client ID** (es público). Ponlo en Render (`GOOGLE_CLIENT_ID`) **y** en Cloudflare Pages
  (`REACT_APP_GOOGLE_CLIENT_ID`), y redespliega ambos (en Pages: *Deployments → Retry deployment*).
- [ ] **9.4 Pantalla de consentimiento.** Mientras la dejes en modo **Testing**, solo pueden entrar los correos que
  agregues como *Test users* (hasta 100). Para <10 usuarios de confianza basta. Para abrirlo a cualquiera hay que
  publicarla, y Google exigirá una política de privacidad pública (ya la tendrás después de la revisión del abogado).

---

## Fase 10. Primer administrador

- [ ] **10.1** Regístrate en la web con tu correo y verifícalo.
- [ ] **10.2** En Render, servicio → pestaña **Shell**:
  `python -m scripts.promote_admin tu-correo@ejemplo.com`
- [ ] **10.3** Cierra sesión y vuelve a entrar. Debe aparecer el panel de administración.

---

## Fase 11. Backups cifrados

- [ ] **11.1 Generar la llave** (en tu máquina; instala `age` con `sudo apt install age`):
  `age-keygen -o avizum-backup.key`. Imprime una clave **pública** (`age1...`). La **privada** es el archivo
  `avizum-backup.key`: guárdala en tu gestor de contraseñas **y** en una copia aparte fuera de tu computadora. **Sin
  ella los backups son inservibles; si la pierdes, no hay recuperación.** Nunca la subas al repo.
- [ ] **11.2 Secretos en GitHub.** *Settings → Secrets and variables → Actions*:
  - Secreto `DATABASE_URL_BACKUP` = la cadena **directa** de Neon con `postgresql://` (sin `+psycopg`) y
    `?sslmode=require`.
  - Secreto `AGE_PUBLIC_KEY` = la clave `age1...`.
  - Variable `PG_MAJOR` = la versión de Postgres de tu proyecto Neon (paso 4.1), si no es 17.
- [ ] **11.3 Correr el workflow una vez:** *Actions → Backup DB → Run workflow*. Debe quedar verde y subir un
  artefacto `avizum-db-backup`.
- [ ] **11.4 Probar la restauración** (obligatorio, un backup que nunca se restauró no es un backup): sigue
  `deployment.md` §8, "Restauración", contra una **rama o base de prueba** de Neon, nunca contra producción. Borra
  el volcado descifrado al terminar (`shred -u`).

---

## Fase 12. Prueba de humo y seguridad en producción

- [ ] **12.1 Prueba de humo completa:** la lista de `deployment.md` §9 (registro, correo, login, Google, chat con citas,
  panel admin, restablecer contraseña).
- [ ] **12.2 Cuántos proxies hay delante** (`TRUSTED_PROXY_COUNT`). Con Render directo debe ser `1` (ya está así). Si
  más adelante activas el proxy naranja de Cloudflare sobre `api.tudominio.com`, sube a `2`. Prueba: con tu red de
  casa haz intentos de login fallidos repetidos hasta recibir `429`; desde datos del celular el login debe seguir
  respondiendo `401`. Si ambas redes reciben `429`, el valor es muy bajo.
- [ ] **12.3 Sentry:** provoca un error a propósito y confirma que aparece sin correos ni texto de chat.
- [ ] **12.4 Carga ligera:** abre 3 a 5 pestañas y haz preguntas al chat a la vez. El worker único debe aguantar.
- [ ] **12.5 Costo real por pregunta:** haz 10 preguntas y revisa en el panel admin y en OpenAI cuánto costaron;
  compáralo con ~US$0.005. Ajusta `GLOBAL_DAILY_COST_USD_LIMIT` si hace falta.

---

## Fase 13. Lanzamiento suave (soft launch)

Para <10 usuarios no hace falta duplicar la infraestructura en un "staging" de pago. En su lugar, el primer
despliegue funciona como staging: existe, pero **solo lo conoce gente de confianza**.

- [ ] **13.1** Agrega a 5 o 10 personas de confianza (como *Test users* de Google si usas Google, o simplemente que se
  registren con correo).
- [ ] **13.2** Pídeles que hagan **preguntas reales** de tránsito y que usen 👍/👎. Dales una semana.
- [ ] **13.3** Revisa el panel admin y Sentry a diario esa semana. Corrige lo que salga por PR normal (CI → merge →
  se despliega solo).
- [ ] **13.4** Si luego quieres un staging real (otra instancia + rama de Neon), cuesta otros ~US$7 al mes; se decide
  después de este paso.

---

## Fase 14. Antes de abrirlo a cualquiera

- [ ] **14.1 Revisión del abogado** de `Terminos.js` y `AvisoLegal.js` (hoy son borradores). Rellenar los marcadores:
  nombre del responsable, domicilio, plazos de conservación, correo para derechos ARCO, y nombrar a los
  proveedores (Neon, Render, Cloudflare, Resend, OpenAI, Sentry, Google). Al cambiar el texto publicado, sube
  `TERMS_VERSION` en `backend/app/core/config.py` y `TERMINOS_VERSION` en `Terminos.js`.
- [ ] **14.2 Preguntas para el abogado** (de la revisión de sanciones): (a) Art. 8 VI/VII del Reglamento en la Gaceta
  tiene la fracción VII en blanco y la cláusula de 5/7/10 queda bajo ella; (b) Art. 62 exceptúa el pronto pago del 50%
  para el "art. 33 fr. II", pero la multa de 40 UMA es el párrafo final: ¿la excepción la cubre? (el chat hoy dice que
  sí).
- [ ] **14.3 CSP obligatoria.** Con el sitio en producción, recorre todo el sitio con la consola abierta (F12) y busca
  mensajes `[Report Only] Refused to load`. Si no hay ninguno, cambia en `frontend/public/_headers`
  `Content-Security-Policy-Report-Only` por `Content-Security-Policy` (dímelo y lo hago por PR). Si algo se rompe,
  se revierte con ese mismo cambio de una línea.
- [ ] **14.4 Aviso visible** en el chat de que no sustituye asesoría legal (ya existe; compruébalo en producción).

---

## Fase 15. Que se vea como lo que es: trabajo de un desarrollador senior

Lo técnico ya está (CI/CD, pruebas contra Postgres real, migraciones, evaluación medida del RAG, seguridad, backups
cifrados, observabilidad, tope de costos). Esta fase es presentación:

- [ ] **15.1** En el README: insignia de CI verde, enlace a la app en vivo, y una sección "Cómo probarlo en 1 minuto"
  con una pregunta de ejemplo lista. (Dímelo cuando la URL exista y lo hago.)
- [ ] **15.2** Un diagrama de arquitectura simple en el README (puedo generarlo).
- [ ] **15.3** Fija (*pin*) el repo en tu perfil de GitHub y pon la URL en tu LinkedIn y CV.
- [ ] **15.4** Revisa el repo como si fueras un reclutador: abre el README en una ventana de incógnito, el historial de
  PRs, y que no haya nada que no quieras mostrar.
- [ ] **15.5** Ten un plan para cuando alguien te pregunte "¿cómo despliegas?": este mismo documento y `render.yaml`
  son la respuesta.

---

## Fase 16. Mantenimiento: calendario

| Cuándo | Qué | Cómo |
|---|---|---|
| **Cada merge a `main`** | Se despliega solo | nada que hacer; vigila que Render y Pages queden en verde |
| **Diario** | Backup cifrado y vigilancia de fuentes | GitHub Actions; abre un Issue si cambia una fuente oficial |
| **Cuando abra un Issue `[Fuente]`** | Reforma legal | `fetch_sources --only <slug> --refresh`, `ingest_sources --only <slug>`, revisar sanciones `stale`, `sources accept` (ver el texto del Issue) |
| **Antes del 31 de enero de 2027** | **UMA vence** | cada febrero, INEGI publica el valor nuevo; actualiza en Render `UMA_VALUE`, `UMA_VALID_FROM`, `UMA_VALID_UNTIL` |
| **Cada mes** | PR agrupado de Dependabot | revisa que CI quede verde y mergea |
| **Cada ~2 meses** | Restauración de prueba del backup | para confirmar que sigue funcionando |
| **Si GitHub desactiva los workflows programados** (tras ~60 días sin actividad en el repo) | Reactivar | *Actions → habilitar el workflow* |

## Plan de reversa (si algo sale mal)

- **Backend:** Render → *Deploys → Rollback* al despliegue anterior. Las migraciones **no** se deshacen solas
  (`deployment.md` §10).
- **Frontend:** Cloudflare Pages → *Deployments → Rollback*.
- **Datos:** punto en el tiempo de Neon, o el backup cifrado.
- **Secreto filtrado:** rota primero el secreto (Neon, OpenAI, Resend, `JWT_SECRET_KEY`), luego redespliega.

## Resumen de dependencias entre fases

```
1 decisiones ─► 2 GitHub ─► 3 cuentas+dominio ─► 4 Neon ─► 5 Render ─► 6 datos ─► 7 Pages ─► 8 Resend ─► 10 admin
                                                                                      │          │
                                                                                      └► 9 Google └► 11 backups ─► 12 humo ─► 13 soft launch ─► 14 legal ─► 15 pulido
```
