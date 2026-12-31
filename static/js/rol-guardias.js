/* Rol de guardias: calendario mensual editable con la forma de la planilla de la compañía */
(() => {
    const CASILLAS = [
        ['a_cargo', 0, 'A CARGO:'],
        ['conductor', 0, 'CONDUCTOR:'],
        ...[0, 1, 2, 3, 4].map((n) => ['voluntario', n, 'VOLUNTARIO:']),
    ];
    // Lunes a viernes una columna; sábado y domingo dos (diurna y nocturna).
    // El fin de semana va del viernes en la noche al domingo de día; el domingo en la noche parte el turno semanal.
    const COLUMNAS = [
        [0, 'nocturna', 'SEMANAL desde 22:00'], [1, 'nocturna', 'SEMANAL desde 22:00'],
        [2, 'nocturna', 'SEMANAL desde 22:00'], [3, 'nocturna', 'SEMANAL desde 22:00'],
        [4, 'nocturna', 'NOCTURNA 21:00 a 14:00'],
        [5, 'diurna', 'DIURNA 14:00 a 21:00'], [5, 'nocturna', 'NOCTURNA 21:00 a 14:00'],
        [6, 'diurna', 'DIURNA 14:00 a 21:00'], [6, 'nocturna', 'SEMANAL desde 22:00'],
    ];
    // Lo que pasó en cada guardia (pestaña Asistencia)
    const ASISTENCIA = {
        asistio: 'Asistió', reemplazo: 'Dejó reemplazo', recupera: 'Recuperará otro día', falto: 'No asistió',
    };
    const $ = (id) => document.getElementById(id);
    // Desde el portal del voluntario el calendario es solo para mirar
    const PORTAL = document.body.dataset.portal === '1';
    let yo = null;
    const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;
    const pendientes = new Set();
    let carga = 0;
    let personas = new Map();  // id -> etiqueta
    let cuotas = {};  // id -> guardias al mes
    let listaVoluntarios = [];
    let asignadas = new Map();  // id -> guardias de fin de semana anotadas en el mes
    let modo = 'rol';  // 'rol' (armar) o 'asistencia' (marcar lo que pasó)
    let puedeEditar = false;
    let mesVisto = null;  // [anio, mes]
    const datosCasilla = new Map();  // clave -> casilla guardada

    function estado(texto, error = false) {
        $('rgEstado').textContent = texto;
        $('rgEstado').classList.toggle('is-error', error);
        $('rgEstado').classList.remove('is-aviso');
    }

    async function pedir(url, opciones = {}) {
        let respuesta;
        try {
            respuesta = await fetch(url, { ...opciones, headers: { 'X-CSRFToken': csrf, ...opciones.headers } });
        } catch {
            throw new Error('Sin conexión con el sistema');
        }
        if (respuesta.status === 401) { window.location.href = PORTAL ? '/portal/' : '/'; throw new Error('Tu sesión terminó'); }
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

    const fechaCorta = (f) => f.split('-').reverse().join('-');

    const porConfirmar = (c) => Boolean(c) && !c.asistencia && Boolean(c.autoregistro_en);

    function describirAsistencia(c) {
        if (porConfirmar(c)) return 'Marcó desde su celular, falta confirmar';
        if (!c || !c.asistencia) return '';
        if (c.asistencia === 'reemplazo') return `Dejó reemplazo: ${c.reemplazo_texto}`;
        if (c.asistencia === 'recupera') return `Recuperará el ${fechaCorta(c.recupera_fecha)}`;
        return ASISTENCIA[c.asistencia];
    }

    function pintarCasilla(input, casilla) {
        const llave = clave(input.dataset);
        if (casilla) datosCasilla.set(llave, casilla); else datosCasilla.delete(llave);
        Object.keys(ASISTENCIA).forEach((a) => input.classList.toggle(`is-a-${a}`, Boolean(casilla) && casilla.asistencia === a));
        input.classList.toggle('is-a-porconfirmar', porConfirmar(casilla));
        input.classList.toggle('is-yo', PORTAL && Boolean(casilla) && casilla.voluntario_id === yo);
        input.value = casilla ? casilla.texto : '';
        input.dataset.guardado = input.value;
        input.dataset.voluntario = (casilla && casilla.voluntario_id) || '';
        const desconocido = Boolean(casilla) && !casilla.voluntario_id && !casilla.cargo;
        input.classList.toggle('is-desconocido', desconocido);
        input.title = desconocido ? 'No se reconoce entre los voluntarios activos, o calza con más de uno' : [casilla && casilla.cargo, input.value].filter(Boolean).join(' · ');
        if (modo === 'asistencia' && casilla) {
            input.title = `${casilla.texto}: ${describirAsistencia(casilla) || 'sin marcar'}${puedeEditar ? ' · clic para marcar' : ''}`;
        }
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
        datosCasilla.clear();
        mesVisto = [anio, mes];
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
            semana.forEach((c) => {
                const td = celda(turnos, c && c.titulo ? 'rg-turno' : '', c ? c.titulo : '');
                if (!c) return;
                // Amarillo la diurna y rojo la nocturna de fin de semana; gris el turno semanal
                const finde = cuentaParaCuota(iso(c.fecha), c.turno);
                td.classList.add(!finde ? 'rg-t-semanal' : c.turno === 'diurna' ? 'rg-t-diurna' : 'rg-t-nocturna');
            });

            const fechas = cuerpo.insertRow();
            semana.forEach((c) => celda(fechas, c ? 'rg-fecha' : '', c ? c.fecha.toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) : ''));

            CASILLAS.forEach(([rol, posicion, etiqueta]) => {
                const fila = cuerpo.insertRow();
                semana.forEach((c) => {
                    const td = celda(fila, c ? 'rg-casilla' : '');
                    if (!c) return;
                    const label = document.createElement('label');
                    const input = document.createElement('input');
                    Object.assign(input, {
                        type: 'text', maxLength: 120, autocomplete: 'off', disabled: !editable, readOnly: modo === 'asistencia',
                    });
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
        resumir();
        if (PORTAL) dibujarAgenda(anio, mes, guardadas);
    }

    // En el celular del voluntario: el mes como lista de días
    const ROL_TEXTO = { a_cargo: 'A cargo', conductor: 'Conductor', voluntario: 'Voluntario' };
    function dibujarAgenda(anio, mes, guardadas) {
        const soloMias = $('rgSoloMias').checked;
        const dias = new Date(anio, mes, 0).getDate();
        const hoy = iso(new Date());
        const tarjetas = [];
        for (let d = 1; d <= dias; d++) {
            const fecha = new Date(anio, mes - 1, d);
            const dia = (fecha.getDay() + 6) % 7;
            const turnos = COLUMNAS.filter(([c]) => c === dia).map(([, turno, titulo]) => {
                const anotados = CASILLAS.map(([rol, posicion]) => guardadas.get(`${iso(fecha)}|${turno}|${rol}|${posicion}`)).filter(Boolean);
                return { turno, titulo, anotados, mia: anotados.some((c) => c.voluntario_id === yo) };
            });
            if (soloMias && !turnos.some((t) => t.mia)) continue;
            const tarjeta = document.createElement('article');
            tarjeta.className = `rg-dia${iso(fecha) === hoy ? ' is-hoy' : ''}`;
            const cab = document.createElement('h3');
            cab.textContent = fecha.toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long' }).replace(/^./, (l) => l.toUpperCase());
            tarjeta.append(cab);
            turnos.filter((t) => !soloMias || t.mia).forEach((t) => {
                const bloque = document.createElement('div');
                bloque.className = `rg-dia-turno${t.mia ? ' is-mia' : ''}`;
                const chip = document.createElement('span');
                const finde = cuentaParaCuota(iso(fecha), t.turno);
                chip.className = `rg-chip ${!finde ? 'rg-t-semanal' : t.turno === 'diurna' ? 'rg-t-diurna' : 'rg-t-nocturna'}`;
                chip.textContent = t.titulo;
                bloque.append(chip);
                if (!t.anotados.length) {
                    bloque.append(Object.assign(document.createElement('p'), { className: 'rg-dia-vacio', textContent: 'Sin anotar' }));
                } else {
                    const lista = document.createElement('ul');
                    t.anotados.forEach((c) => {
                        const li = document.createElement('li');
                        li.className = c.voluntario_id === yo ? 'is-yo' : '';
                        li.append(Object.assign(document.createElement('span'), { textContent: ROL_TEXTO[c.rol] }), document.createTextNode(c.texto));
                        lista.append(li);
                    });
                    bloque.append(lista);
                }
                tarjeta.append(bloque);
            });
            tarjetas.push(tarjeta);
        }
        $('rgDias').replaceChildren(...(tarjetas.length ? tarjetas
            : [Object.assign(document.createElement('p'), { className: 'rg-dia-vacio', textContent: 'No tienes guardias anotadas en este mes.' })]));
    }

    // Cuentan para la cuota solo los turnos de fin de semana: viernes noche, sábado día y noche, domingo día.
    // De domingo en la noche a viernes en la mañana están los turnos semanales.
    function cuentaParaCuota(fecha, turno) {
        const dia = new Date(`${fecha}T12:00:00`).getDay();
        return (dia === 5 && turno === 'nocturna') || dia === 6 || (dia === 0 && turno === 'diurna');
    }

    // Guardias de fin de semana de cada persona contra su cuota, agrupadas como la tabla de la compañía
    function resumir() {
        const turnos = new Map();  // id -> turnos distintos; repetido en un mismo turno cuenta una vez
        document.querySelectorAll('#rgCuerpo input').forEach((i) => {
            const id = i.dataset.voluntario;
            if (!id || !cuentaParaCuota(i.dataset.fecha, i.dataset.turno)) return;
            if (!turnos.has(id)) turnos.set(id, new Set());
            turnos.get(id).add(`${i.dataset.fecha}|${i.dataset.turno}`);
        });
        asignadas = new Map([...turnos].map(([id, t]) => [id, t.size]));
        // Cumplidas: asistió o dejó reemplazo, en turnos de fin de semana
        const cumplidasPor = new Map();
        datosCasilla.forEach((c) => {
            if (!c.voluntario_id || !['asistio', 'reemplazo'].includes(c.asistencia) || !cuentaParaCuota(c.fecha, c.turno)) return;
            const id = String(c.voluntario_id);
            if (!cumplidasPor.has(id)) cumplidasPor.set(id, new Set());
            cumplidasPor.get(id).add(`${c.fecha}|${c.turno}`);
        });
        const cumplidas = new Map([...cumplidasPor].map(([id, t]) => [id, t.size]));
        const conMarcas = [...datosCasilla.values()].some((c) => c.asistencia);

        // Las guardias que pasan la cuota (de la primera que sobra en adelante) quedan en celeste
        document.querySelectorAll('#rgCuerpo input').forEach((i) => {
            const id = i.dataset.voluntario;
            const cuota = cuotas[id];
            const sobra = Boolean(id) && cuota != null && cuentaParaCuota(i.dataset.fecha, i.dataset.turno)
                && [...turnos.get(id)].sort().indexOf(`${i.dataset.fecha}|${i.dataset.turno}`) >= cuota;
            i.classList.toggle('is-sobre-cuota', sobra);
            if (sobra && modo === 'rol') i.title = `${personas.get(Number(id))} ya tenía su cuota completa (${guardias(cuota)} de fin de semana)`;
        });

        // La lista de nombres muestra cuánto lleva cada uno
        $('rgVoluntarios').replaceChildren(...listaVoluntarios.map((v) => {
            const lleva = asignadas.get(String(v.id)) || 0;
            const cuota = cuotas[v.id];
            const detalle = [v.clave && `Clave ${v.clave}`,
                cuota != null ? `lleva ${lleva} de ${cuota}${lleva > cuota ? ' (se pasó)' : lleva === cuota ? ' (completo)' : ''}` : lleva ? `lleva ${lleva}` : ''];
            return new Option(detalle.filter(Boolean).join(' · '), v.etiqueta);
        }));

        const textoDe = (id) => ([...datosCasilla.values()].find((c) => String(c.voluntario_id) === id) || { texto: `#${id}` }).texto;
        const grupos = new Map();
        const agregar = (grupo, id) => {
            if (!grupos.has(grupo)) grupos.set(grupo, []);
            grupos.get(grupo).push({
                nombre: personas.get(Number(id)) || textoDe(id), hechas: asignadas.get(id) || 0, cuota: cuotas[id], cumplio: cumplidas.get(id) || 0,
            });
        };
        Object.keys(cuotas).forEach((id) => { if (cuotas[id] > 0 || asignadas.has(id)) agregar(cuotas[id], id); });
        [...asignadas.keys()].filter((id) => !(id in cuotas)).forEach((id) => agregar(null, id));

        const orden = [...grupos.keys()].sort((a, b) => (b ?? -1) - (a ?? -1));
        $('rgGrupos').replaceChildren(...orden.map((n) => {
            const tabla = document.createElement('table');
            const titulo = n == null ? 'Sin cuota' : n === 0 ? 'Cuota 0' : `${n} ${n === 1 ? 'guardia' : 'guardias'}`;
            const cabeza = tabla.createTHead();
            cabeza.insertRow().append(Object.assign(document.createElement('th'), { colSpan: conMarcas ? 3 : 2, textContent: titulo }));
            if (conMarcas) {
                const sub = cabeza.insertRow();
                ['Nombre', 'Anotadas', 'Cumplió'].forEach((t) => sub.append(Object.assign(document.createElement('th'), { textContent: t, className: 'rg-sub' })));
            }
            const cuerpo = tabla.createTBody();
            grupos.get(n).sort((a, b) => a.nombre.localeCompare(b.nombre, 'es')).forEach((p) => {
                const fila = cuerpo.insertRow();
                fila.insertCell().textContent = p.nombre;
                const total = fila.insertCell();
                total.textContent = p.cuota == null ? p.hechas : `${p.hechas} / ${p.cuota}`;
                if (p.cuota != null && p.hechas !== p.cuota) total.className = p.hechas < p.cuota ? 'is-falta' : 'is-sobra';
                if (conMarcas) {
                    const cumplio = fila.insertCell();
                    cumplio.textContent = p.cuota == null ? p.cumplio : `${p.cumplio} / ${p.cuota}`;
                    if (p.cuota != null && p.cumplio >= p.cuota) cumplio.className = 'is-cumplio';
                }
            });
            return tabla;
        }));
        $('rgResumen').hidden = PORTAL || !puedeEditar || orden.length === 0;
        resumirAsistencia();
    }

    // Suma de asistencia del mes, de todos los turnos (también los semanales)
    function resumirAsistencia() {
        const filas = new Map();
        const fila = (nombre) => {
            if (!filas.has(nombre)) filas.set(nombre, { nombre, asistio: 0, reemplazo: 0, recupera: 0, falto: 0, hizo: 0 });
            return filas.get(nombre);
        };
        const nombreDe = (id, texto) => (id && personas.get(id)) || texto;
        datosCasilla.forEach((c) => {
            if (!c.asistencia) return;
            fila(nombreDe(c.voluntario_id, c.texto))[c.asistencia] += 1;
            if (c.asistencia === 'reemplazo') fila(nombreDe(c.reemplazo_id, c.reemplazo_texto)).hizo += 1;
        });
        const cuerpo = $('rgAsisCuerpo');
        cuerpo.replaceChildren();
        [...filas.values()].sort((a, b) => a.nombre.localeCompare(b.nombre, 'es')).forEach((p) => {
            const tr = cuerpo.insertRow();
            [p.nombre, p.asistio, p.reemplazo, p.recupera, p.falto, p.hizo].forEach((v) => { tr.insertCell().textContent = v || ''; });
        });
        $('rgAsisResumen').hidden = PORTAL || filas.size === 0;
        const pendientesConfirmar = [...datosCasilla.values()].filter(porConfirmar).length;
        $('rgPorConfirmar').textContent = pendientesConfirmar
            ? `${pendientesConfirmar} ${pendientesConfirmar === 1 ? 'guardia marcada' : 'guardias marcadas'} desde el celular por confirmar.` : '';
    }

    const guardias = (n) => `${n} ${n === 1 ? 'guardia' : 'guardias'}`;

    // "Cristian Vera ya tenía su cuota completa" al anotar a alguien que ya completó la cuota
    function avisoCuota(casilla, fecha, turno) {
        const id = casilla && casilla.voluntario_id;
        const cuota = id ? cuotas[id] : undefined;
        if (cuota == null || !cuentaParaCuota(fecha, turno)) return '';
        const lleva = asignadas.get(String(id)) || 0;
        const nombre = personas.get(id);
        if (lleva > cuota) return `Ojo: ${nombre} ya tenía su cuota completa (${guardias(cuota)} de fin de semana); con esta lleva ${lleva}`;
        if (lleva === cuota) return `Guardado. ${nombre} completó su cuota: ${guardias(cuota)} de fin de semana`;
        return '';
    }

    async function cargar() {
        const [anio, mes] = $('rgMes').value.split('-').map(Number);
        if (!anio || !mes) return;
        const esta = ++carga;
        estado('Cargando…');
        try {
            await Promise.allSettled([...pendientes]);
            const datos = await pedir(`${PORTAL ? '/api/portal/rol-guardias/calendario/' : '/api/rol-guardias/'}?anio=${anio}&mes=${mes}`);
            yo = datos.yo || null;
            if (esta !== carga) return;  // ya se pidió otro mes
            const nombreMes = new Date(anio, mes - 1, 1).toLocaleDateString('es-CL', { month: 'long' });
            $('rgTitulo').textContent = `GUARDIAS ${nombreMes.toUpperCase()} ${anio}`;
            personas = new Map(datos.voluntarios.map((v) => [v.id, v.etiqueta]));
            cuotas = datos.cuotas || {};
            listaVoluntarios = datos.voluntarios;
            puedeEditar = datos.puede_editar;
            $('rgSubir').hidden = !puedeEditar;
            $('rgCuotas').hidden = PORTAL || !puedeEditar;
            mostrarAyuda();
            // La cuenta del Teniente Cuarto vuelve a su panel
            $('rgVolver').href = PORTAL ? '/portal/panel/#guardias' : datos.solo_guardias ? '/panel-guardias.html' : '/sistema.html';
            $('rgVolver').hidden = false;
            dibujar(anio, mes, datos.casillas, datos.puede_editar);
            window.history.replaceState(null, '', `#${$('rgMes').value}`);
            estado('');
        } catch (err) {
            if (esta !== carga) return;
            $('rgCuerpo').replaceChildren();  // no dejar a la vista un mes que no es el elegido
            $('rgResumen').hidden = true;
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
                resumir();
                const aviso = avisoCuota(datos.casilla, fecha, turno);
                estado(aviso || 'Guardado');
                $('rgEstado').classList.toggle('is-aviso', aviso.startsWith('Ojo'));
            } catch (err) {
                estado(`No se guardó "${texto || 'casilla vacía'}" (${fecha.split('-').reverse().join('-')}): ${err.message}`, true);
            }
        });
        input.tarea = tarea;
        pendientes.add(tarea);
        tarea.finally(() => pendientes.delete(tarea));
    }

    function mostrarAyuda() {
        $('rgAyuda').hidden = modo !== 'rol' || !puedeEditar;
        $('rgAyudaAsis').hidden = modo !== 'asistencia';
        $('rgAyudaAsisEditar').hidden = !puedeEditar;
    }

    function cambiarModo(nuevo) {
        modo = nuevo;
        document.body.classList.toggle('modo-asistencia', modo === 'asistencia');
        $('rgTabRol').setAttribute('aria-pressed', modo === 'rol');
        $('rgTabAsis').setAttribute('aria-pressed', modo === 'asistencia');
        mostrarAyuda();
        if (mesVisto) dibujar(...mesVisto, [...datosCasilla.values()], puedeEditar);
    }

    // Ventana para marcar una guardia
    let enDialogo = null;
    function abrirDialogo(input) {
        const c = datosCasilla.get(clave(input.dataset));
        if (!c) return;
        enDialogo = input;
        const fecha = new Date(`${c.fecha}T12:00:00`).toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long' });
        $('rgDlgTitulo').textContent = c.texto;
        $('rgDlgSub').textContent = `${fecha} · ${c.turno === 'diurna' ? 'diurna' : 'nocturna'} · ${describirAsistencia(c) || 'sin marcar'}`;
        $('rgDlgReemplazo').hidden = c.asistencia !== 'reemplazo';
        $('rgDlgRecupera').hidden = c.asistencia !== 'recupera';
        $('rgDlgNombre').value = c.reemplazo_texto || '';
        $('rgDlgFecha').value = c.recupera_fecha || '';
        $('rgDlgFecha').min = iso(new Date(new Date(`${c.fecha}T12:00:00`).getTime() + 864e5));
        $('rgDlgError').textContent = '';
        $('rgDlgAuto').textContent = c.autoregistro_en
            ? `Marcó desde su celular el ${new Date(c.autoregistro_en).toLocaleString('es-CL', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}, a ${c.autoregistro_distancia} m del cuartel.${porConfirmar(c) ? ' Si estuvo, confirma con "Asistió".' : ''}`
            : '';
        $('rgDialogo').showModal();
    }

    async function marcar(asistencia) {
        const input = enDialogo;
        const { fecha, turno, rol, posicion } = input.dataset;
        $('rgDlgError').textContent = '';
        try {
            const datos = await pedir('/api/rol-guardias/asistencia/', {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    fecha, turno, rol, posicion: Number(posicion), asistencia,
                    reemplazo: asistencia === 'reemplazo' ? $('rgDlgNombre').value : '',
                    recupera_fecha: asistencia === 'recupera' ? $('rgDlgFecha').value : '',
                }),
            });
            pintarCasilla(input, datos.casilla);
            resumir();
            $('rgDialogo').close();
            estado(`${datos.casilla.texto}: ${describirAsistencia(datos.casilla) || 'marca quitada'}`);
        } catch (err) {
            $('rgDlgError').textContent = err.message;
        }
    }

    $('rgDlgForm').addEventListener('submit', (e) => {
        e.preventDefault();
        const valor = e.submitter ? e.submitter.value : '';
        if (valor === 'cancelar') { $('rgDialogo').close(); return; }
        if (valor === 'abrir-reemplazo' || valor === 'abrir-recupera') {
            const cual = valor === 'abrir-reemplazo' ? 'rgDlgReemplazo' : 'rgDlgRecupera';
            $('rgDlgReemplazo').hidden = cual !== 'rgDlgReemplazo';
            $('rgDlgRecupera').hidden = cual !== 'rgDlgRecupera';
            $(cual === 'rgDlgReemplazo' ? 'rgDlgNombre' : 'rgDlgFecha').focus();
            return;
        }
        marcar(valor === 'quitar' ? '' : valor);
    });
    $('rgTabRol').addEventListener('click', () => cambiarModo('rol'));
    $('rgTabAsis').addEventListener('click', () => cambiarModo('asistencia'));
    $('rgCuerpo').addEventListener('click', (e) => {
        if (modo === 'asistencia' && puedeEditar && e.target.matches('input') && e.target.value) abrirDialogo(e.target);
    });

    function moverMes(cuanto) {
        const [anio, mes] = $('rgMes').value.split('-').map(Number);
        $('rgMes').value = iso(new Date(anio, mes - 1 + cuanto, 1)).slice(0, 7);
        cargar();
    }

    $('rgCuerpo').addEventListener('change', (e) => { if (modo === 'rol') guardar(e.target); });
    $('rgCuerpo').addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        e.preventDefault();
        if (modo === 'asistencia') { if (puedeEditar && e.target.value) abrirDialogo(e.target); return; }
        const { fecha, turno } = e.target.dataset;
        const columna = [...document.querySelectorAll(`input[data-fecha="${fecha}"][data-turno="${turno}"]`)];
        const siguiente = columna[columna.indexOf(e.target) + 1];
        if (siguiente) siguiente.focus(); else e.target.blur();
    });
    $('rgMes').addEventListener('change', cargar);
    if (PORTAL) $('rgSoloMias').addEventListener('change', () => mesVisto && dibujar(...mesVisto, [...datosCasilla.values()], false));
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

    const pedido = window.location.hash.slice(1);
    $('rgMes').value = /^\d{4}-\d{2}$/.test(pedido) ? pedido : iso(new Date()).slice(0, 7);
    cargar();
})();
