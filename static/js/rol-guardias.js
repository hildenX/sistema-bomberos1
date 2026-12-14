/* Rol de guardias: calendario mensual editable con la forma de la planilla de la compañía */
(() => {
    const CASILLAS = [
        ['a_cargo', 0, 'A CARGO:'],
        ['conductor', 0, 'CONDUCTOR:'],
        ...[0, 1, 2, 3, 4].map((n) => ['voluntario', n, 'VOLUNTARIO:']),
    ];
    // Lunes a viernes una columna; sábado y domingo dos (diurna y nocturna)
    const COLUMNAS = [
        [0, 'nocturna', ''], [1, 'nocturna', ''], [2, 'nocturna', ''], [3, 'nocturna', ''], [4, 'nocturna', ''],
        [5, 'diurna', 'DIURNA 14:00 a 21:00'], [5, 'nocturna', 'NOCTURNA 21:00 a 14:00'],
        [6, 'diurna', 'DIURNA 14:00 a 21:00'], [6, 'nocturna', 'NOCTURNA 21:00'],
    ];
    const $ = (id) => document.getElementById(id);
    const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;
    const pendientes = new Set();
    let carga = 0;

    function estado(texto, error = false) {
        $('rgEstado').textContent = texto;
        $('rgEstado').classList.toggle('is-error', error);
    }

    async function pedir(url, opciones = {}) {
        let respuesta;
        try {
            respuesta = await fetch(url, { ...opciones, headers: { 'X-CSRFToken': csrf, ...opciones.headers } });
        } catch {
            throw new Error('Sin conexión con el sistema');
        }
        if (respuesta.status === 401) { window.location.href = '/'; throw new Error('Tu sesión terminó'); }
        const datos = await respuesta.json().catch(() => ({}));
        if (!respuesta.ok) throw new Error(datos.mensaje || datos.error || 'No se pudo completar la acción');
        return datos;
    }

    const iso = (f) => `${f.getFullYear()}-${String(f.getMonth() + 1).padStart(2, '0')}-${String(f.getDate()).padStart(2, '0')}`;
    const clave = (c) => `${c.fecha}|${c.turno}|${c.rol}|${c.posicion}`;
    const simple = (t) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();

    function celda(fila, clase, texto = '') {
        const td = fila.insertCell();
        td.className = clase;
        td.textContent = texto;
        return td;
    }

    function pintarCasilla(input, casilla) {
        input.value = casilla ? casilla.texto : '';
        input.dataset.guardado = input.value;
        input.dataset.voluntario = (casilla && casilla.voluntario_id) || '';
        const desconocido = Boolean(casilla) && !casilla.voluntario_id && !casilla.cargo;
        input.classList.toggle('is-desconocido', desconocido);
        input.title = desconocido ? 'No se reconoce entre los voluntarios activos, o calza con más de uno' : (casilla && casilla.cargo) || '';
    }

    function marcarRepetidos(fecha, turno) {
        const inputs = [...document.querySelectorAll(`input[data-fecha="${fecha}"][data-turno="${turno}"]`)];
        // El # evita confundir el id de una persona con una clave escrita ("46")
        const quien = (i) => (i.dataset.voluntario ? `#${i.dataset.voluntario}` : simple(i.dataset.guardado));
        inputs.forEach((i) => {
            i.classList.toggle('is-repetido', Boolean(quien(i)) && inputs.some((o) => o !== i && quien(o) === quien(i)));
        });
    }

    function dibujar(anio, mes, casillas, editable) {
        const guardadas = new Map(casillas.map((c) => [clave(c), c]));
        const cuerpo = $('rgCuerpo');
        cuerpo.replaceChildren();
        $('rgPie').replaceChildren();

        const vacios = (new Date(anio, mes - 1, 1).getDay() + 6) % 7;  // días de la 1ª semana antes del día 1
        const dias = new Date(anio, mes, 0).getDate();
        // Como en la planilla, el cuadro de cuotas va en el hueco del comienzo si hay espacio
        const leyendaArriba = vacios >= 4;
        const columnasLeyenda = COLUMNAS.filter(([dia]) => dia < vacios).length;

        for (let lunes = 1 - vacios; lunes <= dias; lunes += 7) {
            const conLeyenda = leyendaArriba && lunes < 1;
            const semana = COLUMNAS.map(([dia, turno, titulo]) => {
                const numero = lunes + dia;
                return numero >= 1 && numero <= dias ? { fecha: new Date(anio, mes - 1, numero), turno, titulo } : null;
            }).slice(conLeyenda ? columnasLeyenda : 0);

            const turnos = cuerpo.insertRow();
            if (conLeyenda) {
                const hueco = celda(turnos, 'rg-con-leyenda');
                hueco.colSpan = columnasLeyenda;
                hueco.rowSpan = CASILLAS.length + 2;
                hueco.append($('rgLeyenda').content.cloneNode(true));
            }
            semana.forEach((c) => celda(turnos, c && c.titulo ? 'rg-turno' : '', c ? c.titulo : ''));

            const fechas = cuerpo.insertRow();
            semana.forEach((c) => celda(fechas, c ? 'rg-fecha' : '', c ? c.fecha.toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) : ''));

            CASILLAS.forEach(([rol, posicion, etiqueta]) => {
                const fila = cuerpo.insertRow();
                semana.forEach((c) => {
                    const td = celda(fila, c ? 'rg-casilla' : '');
                    if (!c) return;
                    const label = document.createElement('label');
                    const input = document.createElement('input');
                    Object.assign(input, { type: 'text', maxLength: 120, autocomplete: 'off', disabled: !editable });
                    Object.assign(input.dataset, { fecha: iso(c.fecha), turno: c.turno, rol, posicion });
                    input.setAttribute('list', 'rgVoluntarios');
                    pintarCasilla(input, guardadas.get(clave(input.dataset)));
                    label.append(etiqueta, input);
                    td.append(label);
                });
            });
            celda(Object.assign(cuerpo.insertRow(), { className: 'rg-separa' }), '').colSpan = COLUMNAS.length;
            semana.forEach((c) => c && marcarRepetidos(iso(c.fecha), c.turno));
        }
        if (!leyendaArriba) $('rgPie').append($('rgLeyenda').content.cloneNode(true));
    }

    async function cargar() {
        const [anio, mes] = $('rgMes').value.split('-').map(Number);
        if (!anio || !mes) return;
        const esta = ++carga;
        estado('Cargando…');
        try {
            await Promise.allSettled([...pendientes]);
            const datos = await pedir(`/api/rol-guardias/?anio=${anio}&mes=${mes}`);
            if (esta !== carga) return;  // ya se pidió otro mes
            const nombreMes = new Date(anio, mes - 1, 1).toLocaleDateString('es-CL', { month: 'long' });
            $('rgTitulo').textContent = `GUARDIAS ${nombreMes.toUpperCase()} ${anio}`;
            $('rgVoluntarios').replaceChildren(...datos.voluntarios.map((v) => new Option(v.clave ? `Clave ${v.clave}` : '', v.etiqueta)));
            $('rgSubir').hidden = $('rgAyuda').hidden = !datos.puede_editar;
            // La cuenta del Teniente Cuarto no tiene más sistema al que volver
            $('rgVolver').hidden = datos.solo_guardias;
            $('rgCuenta').hidden = !datos.solo_guardias;
            dibujar(anio, mes, datos.casillas, datos.puede_editar);
            window.history.replaceState(null, '', `#${$('rgMes').value}`);
            estado('');
        } catch (err) {
            if (esta !== carga) return;
            $('rgCuerpo').replaceChildren();  // no dejar a la vista un mes que no es el elegido
            $('rgTitulo').textContent = 'GUARDIAS';
            estado(err.message, true);
        }
    }

    function guardar(input) {
        const { fecha, turno, rol, posicion } = input.dataset;
        const texto = input.value.trim();
        if (texto === input.dataset.guardado) { input.value = texto; return; }
        // Los guardados de una misma casilla van en orden
        const tarea = (input.tarea || Promise.resolve()).then(async () => {
            estado('Guardando…');
            try {
                const datos = await pedir('/api/rol-guardias/casilla/', {
                    method: 'PUT',
                    keepalive: true,
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ fecha, turno, rol, posicion: Number(posicion), texto }),
                });
                if (input.value.trim() === texto) pintarCasilla(input, datos.casilla);
                marcarRepetidos(fecha, turno);
                estado('Guardado');
            } catch (err) {
                estado(`No se guardó "${texto || 'casilla vacía'}" (${fecha.split('-').reverse().join('-')}): ${err.message}`, true);
            }
        });
        input.tarea = tarea;
        pendientes.add(tarea);
        tarea.finally(() => pendientes.delete(tarea));
    }

    function moverMes(cuanto) {
        const [anio, mes] = $('rgMes').value.split('-').map(Number);
        $('rgMes').value = iso(new Date(anio, mes - 1 + cuanto, 1)).slice(0, 7);
        cargar();
    }

    $('rgCuerpo').addEventListener('change', (e) => guardar(e.target));
    $('rgCuerpo').addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        const { fecha, turno } = e.target.dataset;
        const columna = [...document.querySelectorAll(`input[data-fecha="${fecha}"][data-turno="${turno}"]`)];
        const siguiente = columna[columna.indexOf(e.target) + 1];
        if (siguiente) siguiente.focus(); else e.target.blur();
    });
    $('rgMes').addEventListener('change', cargar);
    $('rgAnterior').addEventListener('click', () => moverMes(-1));
    $('rgSiguiente').addEventListener('click', () => moverMes(1));
    $('rgImprimir').addEventListener('click', () => window.print());

    $('rgArchivo').addEventListener('change', async (e) => {
        const archivo = e.target.files[0];
        e.target.value = '';
        if (!archivo || !confirm(`¿Subir "${archivo.name}"? Reemplaza todo lo que esté anotado en el mes de ese Excel.`)) return;
        const cuerpo = new FormData();
        cuerpo.append('archivo', archivo);
        estado('Subiendo…');
        try {
            await Promise.allSettled([...pendientes]);
            const datos = await pedir('/api/rol-guardias/importar/', { method: 'POST', body: cuerpo });
            $('rgMes').value = `${datos.anio}-${String(datos.mes).padStart(2, '0')}`;
            await cargar();
            const dudas = document.querySelectorAll('#rgCuerpo .is-desconocido').length;
            estado(`${datos.total} casillas cargadas${dudas ? `, ${dudas} sin reconocer (en naranjo)` : ''}`);
        } catch (err) {
            estado(err.message, true);
        }
    });

    $('rgSalir').addEventListener('click', async () => {
        await Promise.allSettled([...pendientes]);
        await fetch('/api/auth/logout/', { method: 'POST' }).catch(() => {});
        localStorage.removeItem('currentUser');
        window.location.href = '/';
    });

    $('rgAbrirClave').addEventListener('click', () => { $('rgFormClave').reset(); $('rgClaveError').textContent = ''; $('rgClave').showModal(); });
    $('rgCerrarClave').addEventListener('click', () => $('rgClave').close());
    $('rgFormClave').addEventListener('submit', async (e) => {
        e.preventDefault();
        const { actual, nueva, repetida } = e.target.elements;
        if (nueva.value !== repetida.value) { $('rgClaveError').textContent = 'La nueva contraseña y su repetición no coinciden'; return; }
        try {
            await pedir('/api/auth/change-own-password/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ current_password: actual.value, new_password: nueva.value }),
            });
            // El token de seguridad cambia con la contraseña: hay que recargar la página
            alert('Tu contraseña se cambió correctamente.');
            window.location.reload();
        } catch (err) {
            $('rgClaveError').textContent = err.message;
        }
    });

    const pedido = window.location.hash.slice(1);
    $('rgMes').value = /^\d{4}-\d{2}$/.test(pedido) ? pedido : iso(new Date()).slice(0, 7);
    cargar();
})();
