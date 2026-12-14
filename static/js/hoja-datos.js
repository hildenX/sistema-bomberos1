(function () {
    const API = '/api/portal/hojas-datos/';
    const form = document.getElementById('hojaForm');
    const estado = document.getElementById('hdEstado');
    const dialogo = document.getElementById('hdDialogo');
    const lista = document.getElementById('hdLista');
    const campos = [...form.querySelectorAll('input')];
    let hojaId = null;      // hoja del historial que se está editando
    let sinGuardar = false;

    async function request(url, options = {}) {
        const r = await fetch(url, { credentials: 'include', ...options });
        const data = await r.json().catch(() => ({}));
        if (r.status === 401) throw new Error('Tu sesión se cerró. Entra de nuevo al portal en otra pestaña y vuelve a intentar: no cierres esta hoja.');
        if (!r.ok) throw new Error(data.error || 'Error de comunicación');
        return data;
    }

    function avisar(texto, error = false) {
        estado.textContent = texto;
        estado.classList.toggle('is-error', error);
    }

    const escapeHtml = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const dos = (n) => String(n).padStart(2, '0');

    function formatoRut(valor) {
        const limpio = valor.replace(/[^0-9kK]/g, '').replace(/^0+/, '').toUpperCase();
        if (limpio.length < 2) return limpio;
        return `${limpio.slice(0, -1).replace(/\B(?=(\d{3})+(?!\d))/g, '.')}-${limpio.slice(-1)}`;
    }

    function leerHoja() {
        return Object.fromEntries(campos.map((c) => [c.name, c.type === 'checkbox' ? c.checked : c.value]));
    }

    function escribirHoja(datos) {
        campos.forEach((c) => {
            if (c.type === 'checkbox') c.checked = datos[c.name] === true;
            else c.value = datos[c.name] || '';
        });
        sinGuardar = false;
    }

    const confirmarPerdida = () => !sinGuardar || confirm('Hay cambios sin guardar en esta hoja. ¿Descartarlos?');

    form.addEventListener('submit', (e) => e.preventDefault());

    form.addEventListener('input', (e) => {
        const c = e.target;
        sinGuardar = true;
        if ('rut' in c.dataset) c.value = formatoRut(c.value);
        // SI / NO: solo uno a la vez
        if (c.dataset.grupo && c.checked) {
            campos.filter((o) => o !== c && o.dataset.grupo === c.dataset.grupo).forEach((o) => { o.checked = false; });
        }
        // Grupo familiar suma adultos y menores, salvo que se haya escrito otra cosa
        if (c.name === 'adultos' || c.name === 'menores') {
            const grupo = form.elements.grupo_familiar;
            const total = (parseInt(form.elements.adultos.value, 10) || 0) + (parseInt(form.elements.menores.value, 10) || 0);
            if (/^\s*\d*\s*$/.test(grupo.value)) grupo.value = total || '';
        }
    });

    form.addEventListener('click', (e) => {
        const boton = e.target.closest('[data-actual]');
        if (!boton) return;
        const d = new Date();
        form.elements[boton.dataset.actual].value = boton.dataset.actual === 'hora'
            ? `${dos(d.getHours())}:${dos(d.getMinutes())}`
            : `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;
        sinGuardar = true;
    });

    window.addEventListener('beforeunload', (e) => { if (sinGuardar) e.preventDefault(); });

    document.getElementById('hdDescargar').addEventListener('click', async (e) => {
        const boton = e.currentTarget;
        boton.disabled = true;
        avisar('Generando PDF…');
        try {
            const { hoja } = await request(hojaId ? `${API}${hojaId}/` : API, {
                method: hojaId ? 'PUT' : 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ datos: leerHoja() }),
            });
            hojaId = hoja.id;
            sinGuardar = false;

            const r = await fetch(`${API}${hojaId}/pdf/`, { credentials: 'include' });
            if (!r.ok) throw new Error('La hoja quedó guardada, pero no se pudo generar el PDF. Intenta de nuevo.');
            const nombre = (/filename="([^"]+)"/.exec(r.headers.get('Content-Disposition')) || [])[1] || 'Hoja_de_datos.pdf';
            await entregar(new File([await r.blob()], nombre, { type: 'application/pdf' }));
            avisar('Hoja guardada en tu historial.');
        } catch (err) {
            avisar(err.message, true);
        } finally {
            boton.disabled = false;
        }
    });

    async function entregar(archivo) {
        if (window.matchMedia('(pointer: coarse)').matches && navigator.canShare && navigator.canShare({ files: [archivo] })) {
            try {
                await navigator.share({ files: [archivo], title: 'Hoja de Datos' });
                return;
            } catch (err) {
                if (err.name === 'AbortError') return;
            }
        }
        const enlace = document.createElement('a');
        enlace.href = URL.createObjectURL(archivo);
        enlace.download = archivo.name;
        enlace.click();
        setTimeout(() => URL.revokeObjectURL(enlace.href), 5000);
    }

    document.getElementById('hdLimpiar').addEventListener('click', () => {
        if (!confirm('¿Limpiar la hoja y empezar una nueva? Las que están en el historial no se borran.')) return;
        hojaId = null;
        escribirHoja({});
        avisar('Hoja nueva.');
    });

    async function cargarHistorial() {
        try {
            const { hojas } = await request(API);
            lista.innerHTML = hojas.length ? hojas.map((h) => `
                <div class="hd-hoja">
                    <div><b>${escapeHtml(h.codigo || 'Sin código')}</b>${h.direccion ? ` · ${escapeHtml(h.direccion)}` : ''}
                        <small>Guardada el ${new Date(h.actualizada).toLocaleString('es-CL', { dateStyle: 'short', timeStyle: 'short' })}</small></div>
                    <button type="button" data-abrir="${h.id}">Abrir</button>
                    <button type="button" data-borrar="${h.id}">Borrar</button>
                </div>`).join('') : '<p>Aún no tienes hojas guardadas.</p>';
        } catch (err) {
            lista.innerHTML = `<p>${escapeHtml(err.message)}</p>`;
        }
    }

    document.getElementById('hdHistorial').addEventListener('click', () => {
        lista.innerHTML = '<p>Cargando…</p>';
        dialogo.showModal();
        cargarHistorial();
    });
    document.getElementById('hdCerrar').addEventListener('click', () => dialogo.close());

    lista.addEventListener('click', async (e) => {
        const { abrir, borrar } = e.target.dataset;
        try {
            if (abrir && confirmarPerdida()) {
                const d = await request(`${API}${abrir}/`);
                hojaId = d.hoja.id;
                escribirHoja(d.datos);
                dialogo.close();
                avisar(`Editando la hoja ${d.hoja.codigo || 'sin código'}. Al descargar se actualiza.`);
            }
            if (borrar && confirm('¿Borrar esta hoja para siempre?')) {
                await request(`${API}${borrar}/`, { method: 'DELETE' });
                if (Number(borrar) === hojaId) { hojaId = null; sinGuardar = true; }
                cargarHistorial();
            }
        } catch (err) {
            alert(err.message);
        }
    });
})();
