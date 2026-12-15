/* Cuotas de guardia: cuántas guardias de fin de semana le tocan a cada voluntario al mes */
(() => {
    const $ = (id) => document.getElementById(id);
    const csrf = document.querySelector('[name=csrfmiddlewaretoken]').value;
    const simple = (t) => String(t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
    let voluntarios = [];

    function estado(texto, error = false) {
        $('cgEstado').textContent = texto;
        $('cgEstado').classList.toggle('is-error', error);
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

    // Resumen agrupado como la tabla de la compañía: "3 guardias", "2 guardias", "1 guardia"
    function dibujarGrupos() {
        const grupos = new Map();
        voluntarios.filter((v) => v.cuota).forEach((v) => {
            if (!grupos.has(v.cuota)) grupos.set(v.cuota, []);
            grupos.get(v.cuota).push(v.etiqueta);
        });
        const sin = voluntarios.filter((v) => v.cuota == null).length;
        $('cgGrupos').replaceChildren(...[...grupos.keys()].sort((a, b) => b - a).map((n) => {
            const caja = document.createElement('section');
            caja.className = 'cg-grupo';
            const titulo = document.createElement('h2');
            titulo.textContent = `${n} ${n === 1 ? 'guardia' : 'guardias'} · ${grupos.get(n).length}`;
            const lista = document.createElement('p');
            lista.textContent = grupos.get(n).sort((a, b) => a.localeCompare(b, 'es')).join(', ');
            caja.append(titulo, lista);
            return caja;
        }));
        if (sin) {
            const nota = document.createElement('p');
            nota.className = 'cg-sub';
            nota.textContent = `${sin} sin cuota.`;
            $('cgGrupos').append(nota);
        }
    }

    function dibujarTabla(editable) {
        const filtro = simple($('cgBuscar').value);
        $('cgCuerpo').replaceChildren(...voluntarios
            .filter((v) => !filtro || simple(`${v.etiqueta} ${v.clave}`).includes(filtro))
            .map((v) => {
                const fila = document.createElement('tr');
                [v.etiqueta, v.clave, v.anios == null ? '—' : v.anios].forEach((t) => { fila.insertCell().textContent = t; });
                const input = Object.assign(document.createElement('input'), {
                    type: 'number', min: 0, max: 31, step: 1, value: v.cuota ?? '', disabled: !editable,
                });
                input.setAttribute('aria-label', `Cuota de ${v.etiqueta}`);
                input.addEventListener('change', () => guardar(v, input));
                fila.insertCell().append(input);
                return fila;
            }));
    }

    async function guardar(v, input) {
        const texto = input.value.trim();
        const cantidad = texto === '' ? null : Number(texto);
        if (cantidad !== null && !(Number.isInteger(cantidad) && cantidad >= 0 && cantidad <= 31)) {
            estado(`La cuota de ${v.etiqueta} debe ser un número entre 0 y 31`, true);
            input.value = v.cuota ?? '';
            return;
        }
        estado('Guardando…');
        try {
            await pedir('/api/rol-guardias/cuotas/', {
                method: 'PUT',
                keepalive: true,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ voluntario_id: v.id, cantidad }),
            });
            v.cuota = cantidad;
            dibujarGrupos();
            estado('Guardado');
        } catch (err) {
            input.value = v.cuota ?? '';
            estado(`No se guardó la cuota de ${v.etiqueta}: ${err.message}`, true);
        }
    }

    (async () => {
        estado('Cargando…');
        try {
            const datos = await pedir('/api/rol-guardias/cuotas/');
            voluntarios = datos.voluntarios;
            $('cgVolver').href = datos.solo_guardias ? '/panel-guardias.html' : '/sistema.html';
            $('cgVolver').hidden = false;
            $('cgBuscar').addEventListener('input', () => dibujarTabla(datos.puede_editar));
            dibujarGrupos();
            dibujarTabla(datos.puede_editar);
            estado('');
        } catch (err) {
            estado(err.message, true);
        }
    })();
})();
