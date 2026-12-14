# Despliegue: cómo publicamos cambios

Guía para publicar cambios del Sistema de Gestión de la Sexta Compañía en el
sitio de pruebas y en producción. Datos verificados en el servidor el
14-12-2026. Lo que no se pudo confirmar está marcado como **PENDIENTE**.

## 1. Sitios y ramas

| Sitio | Rama | Carpeta en el servidor | Servicio | Puerto interno |
|---|---|---|---|---|
| https://cuartelsexta.com (producción) | `main` | `/var/www/bomberos` | `bomberos` | 8000 |
| https://pruebas.cuartelsexta.com | `pruebas` | `/var/www/bomberos-pruebas` | `bomberos-pruebas` | 8001 |
| Bot de Telegram de Tesorería (solo pruebas) | `pruebas` | `/var/www/bomberos-pruebas` | `bomberos-telegram-pruebas` | — |

- Repositorio: https://github.com/hildenX/sistema-bomberos1 (es **público**).
- Ambos sitios corren con Gunicorn detrás de Nginx. La configuración de Nginx
  está en `/etc/nginx/sites-enabled/bomberos` y
  `/etc/nginx/sites-enabled/bomberos-pruebas`.
- Los tres servicios son unidades de systemd habilitadas (arrancan solas al
  reiniciar el servidor). Su definición está en `/etc/systemd/system/<servicio>.service`.

## 2. Entrar al servidor

- Servidor: VPS de Hostinger, IP `187.127.42.191` (a la que apuntan los dos dominios).
- Usuario: `root`, con **llave SSH** (no con contraseña).
- En el PC de Cristian la llave está en `~/.ssh/bomberos_vps`. En otro PC hay que
  copiar esa llave o autorizar una nueva en `/root/.ssh/authorized_keys` del servidor.

```bash
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191
```

## 3. ¿Se actualiza solo al hacer push?

**No.** Hacer push a GitHub no cambia ningún sitio. Hay que entrar al servidor
y correr el script de actualización de cada sitio, que baja la rama
correspondiente desde GitHub:

| Sitio | Script | Qué hace |
|---|---|---|
| Producción | `/var/www/bomberos/actualizar.sh` | `git pull origin main`, instala `requirements-deploy.txt`, `migrate`, `collectstatic`, reinicia `bomberos` |
| Pruebas | `/var/www/bomberos-pruebas/actualizar-pruebas.sh` | `git pull origin pruebas`, instala `requirements-deploy.txt`, `migrate`, `collectstatic`, reinicia `bomberos-pruebas` |

Los dos scripts viven solo en el servidor (no están en el repo). El de pruebas
**no** reinicia el bot de Telegram: hay que hacerlo a mano (ver paso 4.1).

## 4. Publicar un cambio

Regla del proyecto: los cambios grandes van primero a pruebas. El dueño del
proyecto (Cristian) los revisa y dice "súbelo" antes de pasar a producción.
**No publicar en producción sin ese OK.**

Nunca usar `git add -A` ni `git add .`: el repo es público y ya se subieron por
error archivos con datos personales. Agregar siempre los archivos uno por uno.

### 4.1 Pruebas

La rama `pruebas` tiene un historial propio (viene de `tema-cuartel`, ver
sección 7), así que no se puede empujar `main` encima: se mezcla `main` dentro
de `pruebas`. Verificado el 14-12-2026: esa mezcla no da conflictos y deja el
código igual a `main`.

En tu PC, con el cambio ya commiteado en `main`:

```bash
git fetch origin
git checkout -B pruebas origin/pruebas
git merge --no-edit main
git push origin pruebas
git checkout main
```

En el servidor:

```bash
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 "/var/www/bomberos-pruebas/actualizar-pruebas.sh && systemctl restart bomberos-telegram-pruebas"
```

> **PENDIENTE antes del primer `actualizar-pruebas.sh`:** desde fines de
> noviembre, los cambios se copiaron a pruebas archivo por archivo (con `scp`)
> en vez de pasar por la rama. Por eso la carpeta de pruebas tiene archivos
> modificados y archivos nuevos sin seguimiento (`static/css/hoja-datos.css`,
> `static/js/hoja-datos.js`, `static/img/logo_cbpm.png`,
> `templates/portal_voluntario/hoja-datos.html`,
> `templates/portal_voluntario/_hoja_celda.html`) y el `git pull` fallará.
> Su contenido es igual al de `main` (las diferencias son solo saltos de línea),
> así que se pueden descartar **después** de empujar la rama mezclada:
>
> ```bash
> cd /var/www/bomberos-pruebas
> git status --short            # revisar que solo estén esos archivos
> git checkout -- .
> rm static/css/hoja-datos.css static/js/hoja-datos.js static/img/logo_cbpm.png \
>    templates/portal_voluntario/hoja-datos.html templates/portal_voluntario/_hoja_celda.html
> ```
>
> No borrar `actualizar-pruebas.sh`, `.env`, `db.sqlite3` ni `media/`.

### 4.2 Producción

1. Respaldar la base (sección 5.2).
2. Empujar `main` y actualizar:

```bash
git push origin main
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 "/var/www/bomberos/actualizar.sh"
```

3. Comprobar que el servicio quedó activo y que el sitio responde:

```bash
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 "systemctl is-active bomberos"
curl -s -o /dev/null -w '%{http_code}\n' https://cuartelsexta.com/portal/
```

## 5. Bases de datos

### 5.1 Son separadas

| Sitio | Base que usa de verdad |
|---|---|
| Producción | SQLite en `/var/www/bomberos/db.sqlite3` |
| Pruebas | SQLite en `/var/www/bomberos-pruebas/db.sqlite3` (copia vieja de producción, del 26-10-2026) |

Ojo con el `.env` de producción: tiene un `DATABASE_URL` que apunta a una base
PostgreSQL local (`bomberos_db`), pero **Django no lo usa**. `config/settings.py`
lee la base con `dj_database_url.config()`, que solo mira las variables de
entorno del sistema, y `python-decouple` no las carga ahí. Se comprobó en el
servidor: Django en producción reporta `sqlite /var/www/bomberos/db.sqlite3`.

> **PENDIENTE:** decidir qué hacer con la base PostgreSQL `bomberos_db` del
> servidor (existe, pero producción no la usa) y con ese `DATABASE_URL`. Si
> alguien "arregla" la lectura del `.env`, producción pasaría a esa base sin aviso.

### 5.2 Respaldo antes de migrar

No hay respaldo automático: no hay cron ni timer de systemd para esto. Se hace
a mano antes de cada despliegue que toque modelos o migraciones. Se usa la API
de respaldo de SQLite (copia consistente aunque el sitio esté funcionando):

```bash
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 'cd /var/www/bomberos && \
  B=/var/backups/bomberos/manual/db_antes-<motivo>_$(date +%Y%m%d_%H%M%S).sqlite3 && \
  ./venv/bin/python -c "import sqlite3,sys; a=sqlite3.connect(\"db.sqlite3\"); b=sqlite3.connect(sys.argv[1]); a.backup(b); print(b.execute(\"pragma integrity_check\").fetchone()[0], sys.argv[1])" $B'
```

Debe imprimir `ok` y la ruta del respaldo. Los respaldos quedan en
`/var/backups/bomberos/manual/`.

> **PENDIENTE:** instalar un respaldo automático diario (está propuesto desde
> octubre; falta que Cristian lo autorice).

## 6. Volver atrás si algo sale mal

**Código:** se revierte el commit en `main` y se actualiza de nuevo. No usar
`git push --force` en `main`.

```bash
git revert <commit>
git push origin main
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 "/var/www/bomberos/actualizar.sh"
```

**Migraciones:** si el cambio agregó migraciones, primero hay que deshacerlas
mientras el código nuevo sigue en el servidor, y recién después revertir:

```bash
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 "cd /var/www/bomberos && ./venv/bin/python manage.py migrate voluntarios <ultima_migracion_buena>"
```

Para saber cuál es: `./venv/bin/python manage.py showmigrations voluntarios`.

**Base de datos completa:** si los datos quedaron mal, se vuelve al respaldo.
Ojo: se pierde todo lo que se registró después de hacerlo.

```bash
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 'cd /var/www/bomberos && systemctl stop bomberos && \
  cp db.sqlite3 /var/backups/bomberos/manual/db_fallido_$(date +%Y%m%d_%H%M%S).sqlite3 && \
  cp /var/backups/bomberos/manual/<respaldo>.sqlite3 db.sqlite3 && systemctl start bomberos && systemctl is-active bomberos'
```

**Si el servicio no levanta:**

```bash
ssh -i ~/.ssh/bomberos_vps root@187.127.42.191 "journalctl -u bomberos -n 50 --no-pager"
```

## 7. Ramas `pruebas` y `tema-cuartel`, y Render

- **`tema-cuartel`:** el 27-10-2026 se probó ahí un rediseño ("formato B ·
  Cuartel"). No gustó y se revirtió. Su último commit en GitHub (`b9ecd65`,
  31-10-2026) quedó atrás. Hoy no se usa para trabajar.
- **`pruebas`:** es la rama que baja el sitio de pruebas. Nació del historial
  de `tema-cuartel` y ya contiene todo lo de esa rama. Hoy solo sirve para
  publicar en pruebas, mezclando `main` como en la sección 4.1. Estado al
  14-12-2026: está 11 commits detrás de `main` (el sitio de pruebas se puso al
  día copiando archivos, ver el pendiente de 4.1).
- **Render:** el proyecto estuvo preparado para Render, pero esa configuración
  se quitó del repo en el commit `e509436` ("Quita la configuración de Render").
  No queda `render.yaml` ni `build.sh`, y los dos dominios apuntan al VPS.
  Quedan comentarios que mencionan Render en `config/settings.py`.

> **PENDIENTE:** confirmar en la cuenta de Render si sigue existiendo algún
> servicio o base de datos creados ahí. Desde el repo y el servidor no se puede ver.

## 8. Otros pendientes conocidos

- **Bot de Telegram:** corre solo en pruebas. El token y la clave de Groq están
  solo en el `.env` de pruebas. Para llevarlo a producción hace falta:
  - agregar `requests` a `requirements-deploy.txt` (en pruebas se instaló a mano);
  - crear el servicio en producción;
  - apagar el de pruebas (un mismo token no puede atender dos servidores a la vez).

  También se recomendó cambiar el token y la clave antes de pasarlo a
  producción, porque se compartieron en texto plano.
- **Repositorio público:** se recomienda hacerlo privado. Antes hay que darle al
  servidor una llave de despliegue de solo lectura, porque los scripts hacen
  `git pull` por HTTPS sin credenciales y dejarían de funcionar.

## Dónde están los secretos

En este documento no hay contraseñas, tokens ni llaves. Se guardan en:

- `/var/www/bomberos/.env` y `/var/www/bomberos-pruebas/.env` (solo en el
  servidor, nunca en el repo). Para ver qué variables tienen, sin sus valores:
  `grep -o '^[A-Z_]*' .env`.
- La llave SSH: `~/.ssh/bomberos_vps` en el PC desde el que se publica.
- Plantilla de ejemplo, sin valores reales: `.env.example` en el repo.
