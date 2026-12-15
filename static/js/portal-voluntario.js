(function () {
    async function request(url, options = {}) {
        const response = await fetch(url, {
            credentials: 'include',
            ...options,
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || 'Error de comunicación');
        }
        return data;
    }

    async function initLogin() {
        const form = document.getElementById('portalLoginForm');
        if (!form) return;

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const error = document.getElementById('portalLoginError');
            error.textContent = '';
            try {
                await request('/api/portal/auth/login/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        username: form.username.value,
                        password: form.password.value,
                    })
                });
                window.location.href = '/portal/panel/';
            } catch (err) {
                error.textContent = err.message;
            }
        });
    }

    function renderList(containerId, items, htmlEmpty, renderer) {
        const container = document.getElementById(containerId);
        if (!container) return;
        if (!items.length) {
            container.innerHTML = htmlEmpty;
            return;
        }
        container.innerHTML = items.map(renderer).join('');
    }

    function money(value) {
        return new Intl.NumberFormat('es-CL', { style: 'currency', currency: 'CLP', maximumFractionDigits: 0 }).format(value || 0);
    }

    let dashboardCache = null;
    let carrito = [];

    function claveItem(tipo, ref) {
        return `${tipo}:${ref}`;
    }

    function precioUnitarioBeneficio(item) {
        return item.tipo_pago_beneficio === 'extra'
            ? item.precio_tarjeta_extra
            : item.precio_por_tarjeta;
    }

    // El monto de un beneficio siempre se deriva de la cantidad de tarjetas
    // por su precio unitario: el backend exige que coincidan exactamente.
    function recalcularBeneficio(item) {
        item.monto = item.cantidad * precioUnitarioBeneficio(item);
    }

    function controlesBeneficio(item) {
        if (item.tipo_pago !== 'beneficio') return '';
        const maxAttr = item.tipo_pago_beneficio === 'normal' && item.tarjetas_disponibles > 0
            ? `max="${item.tarjetas_disponibles}"`
            : '';
        return `
            <div class="carrito-controles">
                <label>Tipo de venta
                    <select data-cart-tipo="${item.clave}">
                        <option value="normal" ${item.tipo_pago_beneficio === 'normal' ? 'selected' : ''}>Tarjetas asignadas</option>
                        <option value="extra" ${item.tipo_pago_beneficio === 'extra' ? 'selected' : ''}>Tarjetas extra</option>
                    </select>
                </label>
                <label>Cantidad de tarjetas
                    <input type="number" min="1" step="1" ${maxAttr} value="${item.cantidad}" data-cart-cantidad="${item.clave}">
                </label>
                <span class="carrito-precio">${money(precioUnitarioBeneficio(item))} por tarjeta</span>
            </div>
        `;
    }

    function renderCarrito() {
        const vacio = document.getElementById('carritoVacio');
        const itemsDiv = document.getElementById('carritoItems');
        const totalDiv = document.getElementById('carritoTotal');
        const form = document.getElementById('solicitudForm');

        renderDeudas();
        renderResumen();
        if (!carrito.length) {
            vacio.style.display = 'block';
            itemsDiv.innerHTML = '';
            totalDiv.style.display = 'none';
            form.style.display = 'none';
            return;
        }

        vacio.style.display = 'none';
        form.style.display = 'grid';

        itemsDiv.innerHTML = carrito.map((item) => `
            <div class="pv-item">
                <div class="pv-item-top">
                    <span>${escapeHtml(item.nombre_pago)}</span>
                    <b>${money(item.monto)}</b>
                    <button type="button" class="pv-quitar" onclick="quitarDelCarrito('${item.clave}')" aria-label="Quitar ${escapeHtml(item.nombre_pago)}">×</button>
                </div>
                ${controlesBeneficio(item)}
            </div>
        `).join('');

        itemsDiv.querySelectorAll('[data-cart-cantidad]').forEach((input) => {
            input.addEventListener('change', () => {
                actualizarCantidadCarrito(input.getAttribute('data-cart-cantidad'), input.value);
            });
        });

        itemsDiv.querySelectorAll('[data-cart-tipo]').forEach((select) => {
            select.addEventListener('change', () => {
                actualizarTipoBeneficioCarrito(select.getAttribute('data-cart-tipo'), select.value);
            });
        });

        const total = carrito.reduce((sum, item) => sum + item.monto, 0);
        totalDiv.style.display = 'block';
        totalDiv.innerHTML = `<span>Total a transferir</span><b>${money(total)}</b>`;

        if (!document.getElementById('fecha_pago').value) {
            document.getElementById('fecha_pago').value = new Date().toISOString().slice(0, 10);
        }
    }

    function agregarAlCarrito(item) {
        if (carrito.some((existing) => existing.clave === item.clave)) return;
        carrito.push(item);
        renderCarrito();
    }

    function limitarCantidadBeneficio(item, cantidad) {
        let valor = parseInt(cantidad, 10);
        if (!Number.isFinite(valor) || valor < 1) valor = 1;
        if (item.tipo_pago_beneficio === 'normal' && item.tarjetas_disponibles > 0) {
            valor = Math.min(valor, item.tarjetas_disponibles);
        }
        return valor;
    }

    function actualizarCantidadCarrito(clave, valor) {
        const item = carrito.find((existing) => existing.clave === clave);
        if (!item || item.tipo_pago !== 'beneficio') return;
        item.cantidad = limitarCantidadBeneficio(item, valor);
        recalcularBeneficio(item);
        renderCarrito();
    }

    function actualizarTipoBeneficioCarrito(clave, valor) {
        const item = carrito.find((existing) => existing.clave === clave);
        if (!item || item.tipo_pago !== 'beneficio') return;
        item.tipo_pago_beneficio = valor === 'extra' ? 'extra' : 'normal';
        item.cantidad = limitarCantidadBeneficio(item, item.cantidad);
        recalcularBeneficio(item);
        renderCarrito();
    }

    function bindDashboardActions() {
        window.quitarDelCarrito = (clave) => {
            carrito = carrito.filter((item) => item.clave !== clave);
            renderCarrito();
        };

        window.agregarCuotaCarrito = (mes, anio, monto) => {
            agregarAlCarrito({
                clave: claveItem('cuota', `${anio}-${mes}`),
                tipo_pago: 'cuota',
                nombre_pago: `Cuota ${String(mes).padStart(2, '0')}/${anio}`,
                monto,
                cuota_mes: mes,
                cuota_anio: anio,
            });

            const atrasadas = (dashboardCache.cuotas.pendientes || [])
                .filter((c) => (c.anio < anio) || (c.anio === anio && c.mes < mes));
            if (atrasadas.length) {
                atrasadas.forEach((c) => agregarAlCarrito({
                    clave: claveItem('cuota', `${c.anio}-${c.mes}`),
                    tipo_pago: 'cuota',
                    nombre_pago: `Cuota ${String(c.mes).padStart(2, '0')}/${c.anio}`,
                    monto: c.monto,
                    cuota_mes: c.mes,
                    cuota_anio: c.anio,
                }));
                const ok = document.getElementById('solicitudOk');
                const nombres = atrasadas.map((c) => `${String(c.mes).padStart(2, '0')}/${c.anio}`).join(', ');
                ok.textContent = `Se agregaron también las cuotas atrasadas: ${nombres}.`;
            }
        };

        window.agregarBeneficioCarrito = (id) => {
            const beneficio = (dashboardCache.beneficios || []).find((b) => b.asignacion_id === id);
            if (!beneficio) return;

            const hayDisponibles = beneficio.tarjetas_disponibles > 0;
            const item = {
                clave: claveItem('beneficio', id),
                tipo_pago: 'beneficio',
                nombre_pago: beneficio.nombre,
                monto: 0,
                asignacion_beneficio_id: id,
                tipo_pago_beneficio: hayDisponibles ? 'normal' : 'extra',
                cantidad: hayDisponibles ? beneficio.tarjetas_disponibles : 1,
                precio_por_tarjeta: beneficio.precio_por_tarjeta,
                precio_tarjeta_extra: beneficio.precio_tarjeta_extra,
                tarjetas_disponibles: beneficio.tarjetas_disponibles,
            };
            recalcularBeneficio(item);
            agregarAlCarrito(item);
        };

        window.agregarRifaCarrito = (id) => {
            const rifa = (dashboardCache.rifas || []).find((r) => r.asignacion_id === id);
            if (!rifa) return;

            agregarAlCarrito({
                clave: claveItem('rifa', id),
                tipo_pago: 'rifa',
                nombre_pago: rifa.nombre,
                monto: rifa.monto_pendiente,
                asignacion_rifa_id: id,
            });
        };

        window.agregarAniversarioCarrito = (id) => {
            const a = ((dashboardCache || {}).aniversario || []).find((x) => x.cuota_aniversario_id === id);
            if (!a) return;
            agregarAlCarrito({
                clave: claveItem('aniversario', id),
                tipo_pago: 'aniversario',
                nombre_pago: a.nombre,
                monto: a.monto,
                cuota_aniversario_id: id,
            });
        };

        window.agregarTodoCarrito = () => {
            const d = dashboardCache || {};
            (d.aniversario || []).forEach((a) => window.agregarAniversarioCarrito(a.cuota_aniversario_id));
            ((d.cuotas && d.cuotas.pendientes) || []).forEach((c) => agregarAlCarrito({
                clave: claveItem('cuota', `${c.anio}-${c.mes}`), tipo_pago: 'cuota',
                nombre_pago: `Cuota ${String(c.mes).padStart(2, '0')}/${c.anio}`, monto: c.monto, cuota_mes: c.mes, cuota_anio: c.anio,
            }));
            (d.beneficios || []).forEach((b) => window.agregarBeneficioCarrito(b.asignacion_id));
            (d.rifas || []).filter((r) => r.puede_pagar).forEach((r) => window.agregarRifaCarrito(r.asignacion_id));
            irATab('finanzas');
            document.getElementById('solicitudFormPanel').scrollIntoView({ behavior: 'smooth', block: 'start' });
        };

        window.cerrarSesionPortal = async () => {
            await request('/api/portal/auth/logout/', { method: 'POST' });
            window.location.href = '/portal/';
        };
    }


    function escapeHtml(v) {
        return String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }

    const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
    const capital = (t) => t ? t[0].toUpperCase() + t.slice(1) : '';
    const enCarrito = (clave) => carrito.some((i) => i.clave === clave);

    function deudasTotales() {
        const d = dashboardCache || {};
        const cuotas = ((d.cuotas && d.cuotas.pendientes) || []).reduce((s, c) => s + Number(c.monto || 0), 0);
        const beneficios = (d.beneficios || []).reduce((s, b) => s + Number(b.monto_pendiente || 0), 0);
        const rifas = (d.rifas || []).reduce((s, r) => s + Number(r.monto_pendiente || 0), 0);
        const aniversario = (d.aniversario || []).reduce((s, a) => s + Number(a.monto || 0), 0);
        return { cuotas, beneficios, rifas, aniversario, total: cuotas + beneficios + rifas + aniversario };
    }

    function renderResumen() {
        const cont = document.getElementById('pvResumen');
        if (!cont || !dashboardCache) return;
        const t = deudasTotales();
        if (!t.total) {
            cont.className = 'pv-resumen is-ok';
            cont.innerHTML = '<div><span class="pv-resumen-lbl">Estás al día</span><b>$0</b></div><p>No tienes cuotas, beneficios, rifas ni cuota de aniversario pendientes.</p>';
            return;
        }
        const partes = [['Cuotas', t.cuotas], ['Aniversario', t.aniversario], ['Beneficios', t.beneficios], ['Rifas', t.rifas]].filter(([, m]) => m > 0);
        const todoAgregado = carrito.length && carrito.reduce((s, i) => s + i.monto, 0) >= t.total;
        cont.className = 'pv-resumen';
        cont.innerHTML = `
            <div><span class="pv-resumen-lbl">Total que debes</span><b>${money(t.total)}</b></div>
            <ul>${partes.map(([n, m]) => `<li><span>${n}</span>${money(m)}</li>`).join('')}</ul>
            ${todoAgregado ? '<span class="pv-agregado">Todo en tu pago ✓</span>' : '<button type="button" class="pv-btn is-pri" onclick="agregarTodoCarrito()">Pagar todo</button>'}`;
    }

    function botonAgregar(clave, onclick) {
        return enCarrito(clave)
            ? '<span class="pv-agregado">En tu pago ✓</span>'
            : `<button type="button" class="pv-btn is-sec" onclick="${onclick}">Agregar</button>`;
    }

    function renderDeudas() {
        const cont = document.getElementById('pvDeudas');
        if (!cont || !dashboardCache) return;
        const d = dashboardCache;
        const bloques = [];
        const cuotas = (d.cuotas && d.cuotas.pendientes) || [];
        if (cuotas.length) {
            bloques.push('<h3>Cuotas sociales</h3>' + cuotas.map((c) => `
                <div class="pv-deuda">
                    <div><b>${capital(MESES[c.mes - 1])} ${c.anio}</b></div>
                    <span class="pv-monto">${money(c.monto)}</span>
                    ${botonAgregar(claveItem('cuota', `${c.anio}-${c.mes}`), `agregarCuotaCarrito(${c.mes}, ${c.anio}, ${c.monto})`)}
                </div>`).join(''));
        }
        if ((d.aniversario || []).length) {
            bloques.push('<h3>Cuota de aniversario</h3>' + d.aniversario.map((a) => `
                <div class="pv-deuda">
                    <div><b>Aniversario ${a.anio}</b><small>Pago único acordado en asamblea</small></div>
                    <span class="pv-monto">${money(a.monto)}</span>
                    ${botonAgregar(claveItem('aniversario', a.cuota_aniversario_id), `agregarAniversarioCarrito(${a.cuota_aniversario_id})`)}
                </div>`).join(''));
        }
        if ((d.beneficios || []).length) {
            bloques.push('<h3>Beneficios</h3>' + d.beneficios.map((b) => `
                <div class="pv-deuda">
                    <div><b>${escapeHtml(capital(b.nombre))}</b><small>${b.tarjetas_disponibles} tarjeta${b.tarjetas_disponibles === 1 ? '' : 's'} por pagar · ${money(b.precio_por_tarjeta)} c/u</small></div>
                    <span class="pv-monto">${money(b.monto_pendiente)}</span>
                    ${botonAgregar(claveItem('beneficio', b.asignacion_id), `agregarBeneficioCarrito(${b.asignacion_id})`)}
                </div>`).join(''));
        }
        if ((d.rifas || []).length) {
            bloques.push('<h3>Rifas</h3>' + d.rifas.map((r) => `
                <div class="pv-deuda">
                    <div><b>${escapeHtml(capital(r.nombre))}</b>${r.puede_pagar ? '' : '<small>Retira los talonarios antes de pagar</small>'}</div>
                    <span class="pv-monto">${money(r.monto_pendiente)}</span>
                    ${r.puede_pagar ? botonAgregar(claveItem('rifa', r.asignacion_id), `agregarRifaCarrito(${r.asignacion_id})`) : '<span></span>'}
                </div>`).join(''));
        }
        cont.innerHTML = bloques.length ? bloques.join('') : '<div class="pv-vacio">No tienes nada pendiente. ¡Gracias por estar al día!</div>';
    }

    function resumirItems(items) {
        const cuotas = items.filter((i) => i.tipo_pago === 'cuota' && i.cuota_mes)
            .sort((a, b) => (a.cuota_anio - b.cuota_anio) || (a.cuota_mes - b.cuota_mes));
        const otros = items.filter((i) => !(i.tipo_pago === 'cuota' && i.cuota_mes)).map((i) => i.nombre_pago);
        if (!cuotas.length) return otros;
        const anio = cuotas[0].cuota_anio;
        const meses = cuotas.map((c) => c.cuota_mes);
        const seguidos = cuotas.every((c, i) => c.cuota_anio === anio && (i === 0 || c.cuota_mes === meses[i - 1] + 1));
        const txt = meses.length === 1 ? `Cuota ${MESES[meses[0] - 1]} ${anio}`
            : seguidos ? `Cuotas ${MESES[meses[0] - 1]} a ${MESES[meses[meses.length - 1] - 1]} ${anio}`
                : `${meses.length} cuotas`;
        return [txt, ...otros];
    }

    const ESTADO_PV = {
        pendiente: ['En revisión', 'is-pendiente', 'Tesorería revisará tu comprobante pronto.'],
        observada: ['Requiere corrección', 'is-observada', ''],
        aprobada: ['Aprobado', 'is-aprobada', 'Tu pago quedó registrado.'],
        rechazada: ['Rechazado', 'is-rechazada', ''],
        expirada: ['Vencido', 'is-expirada', 'No se corrigió a tiempo. Puedes enviar un pago nuevo.'],
    };

    function renderHistorial(grupos) {
        const cont = document.getElementById('solicitudesHistorial');
        if (!grupos.length) { cont.innerHTML = '<div class="pv-vacio">Aún no has enviado pagos por el portal.</div>'; return; }
        cont.innerHTML = grupos.map((g) => {
            const [label, clase, ayuda] = ESTADO_PV[g.estado] || [g.estado_label, '', ''];
            const f = g.fecha_pago ? new Date(`${g.fecha_pago}T12:00:00`).toLocaleDateString('es-CL') : '';
            return `
                <article class="pv-sol">
                    <div class="pv-sol-top">
                        <div><b>${escapeHtml(capital(resumirItems(g.items).join(' · ')))}</b><small>Transferencia del ${f}</small></div>
                        <div class="pv-sol-der"><span class="pv-pill ${clase}">${label}</span><b>${money(g.monto_total)}</b></div>
                    </div>
                    ${g.feedback_tesorero ? `<p class="pv-sol-msg"><span>Tesorería te dice:</span>${escapeHtml(g.feedback_tesorero)}</p>` : (ayuda ? `<p class="pv-sol-ayuda">${ayuda}</p>` : '')}
                    ${g.observada_hasta && g.estado === 'observada' ? `<p class="pv-sol-ayuda">Corrige antes del ${new Date(g.observada_hasta).toLocaleString('es-CL')}.</p>` : ''}
                </article>`;
        }).join('');
    }

    const TABS = ['inicio', 'guardias', 'finanzas', 'asistencias'];
    let asistenciasCache = null;  // año en curso, para la vista Inicio

    function aplicarTab() {
        const hash = window.location.hash.slice(1);
        const activa = TABS.includes(hash) ? hash : 'inicio';
        TABS.forEach((t) => { document.getElementById(`vista-${t}`).hidden = t !== activa; });
        document.querySelectorAll('.pv-tabs a').forEach((a) => {
            if (a.dataset.tab === activa) a.setAttribute('aria-current', 'page');
            else a.removeAttribute('aria-current');
        });
    }

    function irATab(tab) {
        window.location.hash = tab;
        aplicarTab();
    }

    const fechaCorta = (iso) => new Date(`${iso}T12:00:00`).toLocaleDateString('es-CL', { day: 'numeric', month: 'long', year: 'numeric' });

    function renderPerfil(usuario) {
        const vol = usuario.voluntario;
        document.getElementById('portalNombre').textContent = vol.nombre;
        document.getElementById('portalCargo').textContent = vol.cargos.length ? vol.cargos.join(' · ') : vol.tipo;
        document.getElementById('portalIdent').textContent = [
            vol.clave ? `Clave ${vol.clave}` : '',
            vol.anios_servicio ? `${vol.anios_servicio} año${vol.anios_servicio === 1 ? '' : 's'} de servicio` : '',
        ].filter(Boolean).join(' · ');

        const avatar = document.getElementById('portalAvatar');
        avatar.textContent = vol.nombre.split(' ').filter(Boolean).slice(0, 2).map((p) => p[0]).join('').toUpperCase();
        if (vol.foto) {
            const img = new Image();
            img.alt = '';
            img.onload = () => avatar.replaceChildren(img);
            img.src = vol.foto;
        }

        document.getElementById('pvFicha').innerHTML = [
            ['RUN', vol.rut], ['Usuario', usuario.username], ['Compañía', vol.compania],
            ['Ingreso', vol.fecha_ingreso ? fechaCorta(vol.fecha_ingreso) : ''], ['Teléfono', vol.telefono], ['Correo', vol.email],
        ].filter(([, v]) => v).map(([n, v]) => `<div><dt>${n}</dt><dd>${escapeHtml(v)}</dd></div>`).join('');
    }

    // ==================== ROL DE GUARDIAS ====================
    let rolCache = null;  // [mes actual, mes siguiente]
    const TURNO_ROL = (g) => (!g.fin_de_semana ? 'Semanal' : g.turno === 'diurna' ? 'Diurna' : 'Nocturna');
    const ROL_ROL = { a_cargo: 'A cargo', conductor: 'Conductor', voluntario: 'Voluntario' };
    const nombreMes = (d) => new Date(d.anio, d.mes - 1, 1).toLocaleDateString('es-CL', { month: 'long' });

    function pillAsistencia(g) {
        if (g.asistencia === 'asistio') return '<span class="pv-pill is-aprobada">Asististe</span>';
        if (!g.asistencia && g.autoregistro_en) return '<span class="pv-pill is-pendiente">Marcaste · por confirmar</span>';
        if (g.puede_marcar) return `<button type="button" class="pv-btn is-pri" data-marcar="${escapeHtml([g.fecha, g.turno, g.rol, g.posicion].join('|'))}">Estoy de guardia</button>`;
        if (!g.asistencia && g.marcar_desde) {
            const desde = new Date(g.marcar_desde).toLocaleString('es-CL', { weekday: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
            return `<span class="pv-rol-desde">Aquí marcas tu asistencia desde el ${escapeHtml(desde)}</span>`;
        }
        if (g.asistencia === 'reemplazo') return `<span class="pv-pill is-observada">Te reemplazó ${escapeHtml(g.reemplazo_texto)}</span>`;
        if (g.asistencia === 'recupera') return `<span class="pv-pill is-pendiente">Recuperas el ${escapeHtml(fechaCorta(g.recupera_fecha))}</span>`;
        if (g.asistencia === 'falto') return '<span class="pv-pill is-rechazada">No asististe</span>';
        return '';
    }

    const hoyIso = () => {
        const a = new Date();
        return `${a.getFullYear()}-${String(a.getMonth() + 1).padStart(2, '0')}-${String(a.getDate()).padStart(2, '0')}`;
    };
    const claseTurno = (g) => (!g.fin_de_semana ? 'is-semanal' : g.turno === 'diurna' ? 'is-diurna' : 'is-nocturna');

    function renderRol() {
        const cont = document.getElementById('pvRol');
        if (!rolCache) {
            cont.innerHTML = '<div class="pv-vacio">No se pudo cargar el rol de guardias.</div>';
            return;
        }
        document.getElementById('pvVerCalendario').href = `/portal/calendario-guardias/#${rolCache[0].anio}-${String(rolCache[0].mes).padStart(2, '0')}`;
        const meses = rolCache.filter((d) => d.guardias.length || d.reemplazos.length);
        if (!meses.length) {
            cont.innerHTML = '<div class="pv-vacio">Todavía no apareces en el rol de guardias de este mes ni del próximo. Puedes revisar el rol completo en <b>Ver calendario</b>.</div>';
            return;
        }
        const hoy = hoyIso();
        const todas = meses.flatMap((d) => [...d.guardias, ...d.reemplazos]);
        const proxima = todas.filter((g) => g.fecha >= hoy).sort((a, b) => (a.fecha + a.turno).localeCompare(b.fecha + b.turno))[0];

        cont.innerHTML = meses.map((d) => {
            const items = [
                ...d.guardias.map((g) => ({ g, rol: ROL_ROL[g.rol], pill: pillAsistencia(g) })),
                ...d.reemplazos.map((g) => ({ g, rol: `Reemplazas a ${g.titular}`, pill: '<span class="pv-pill is-aprobada">Reemplazo</span>' })),
            ].sort((a, b) => (a.g.fecha + a.g.turno).localeCompare(b.g.fecha + b.g.turno));
            const avance = d.cuota ? Math.min(100, Math.round(d.fin_de_semana * 100 / d.cuota)) : 0;
            const resumen = d.cuota != null
                ? `<b>${d.fin_de_semana} de ${d.cuota}</b> guardias de fin de semana${d.fin_de_semana >= d.cuota ? ' · cuota completa' : ''}`
                : `<b>${d.fin_de_semana}</b> guardia${d.fin_de_semana === 1 ? '' : 's'} de fin de semana`;
            return `
                <section class="pv-rol-mes">
                    <div class="pv-rol-mes-cab">
                        <h3>${capital(nombreMes(d))} ${d.anio}</h3>
                        <span>${resumen}</span>
                    </div>
                    ${d.cuota ? `<div class="pv-rol-barra${avance >= 100 ? ' is-completa' : ''}" role="progressbar" aria-valuemin="0" aria-valuemax="${d.cuota}" aria-valuenow="${d.fin_de_semana}" aria-label="Guardias de fin de semana contra tu cuota"><i style="width:${avance}%"></i></div>` : ''}
                    <ul class="pv-rol-lista">${items.map(({ g, rol, pill }) => {
                        const fecha = new Date(`${g.fecha}T12:00:00`);
                        const esProxima = proxima && g === proxima;
                        return `
                        <li class="pv-rol-item${g.fecha < hoy ? ' is-pasada' : ''}${esProxima ? ' is-proxima' : ''}">
                            <div class="pv-rol-fecha" aria-hidden="true">
                                <b>${fecha.getDate()}</b><span>${fecha.toLocaleDateString('es-CL', { weekday: 'short' }).replace('.', '')}</span>
                            </div>
                            <div class="pv-rol-info">
                                <p class="pv-rol-dia">${escapeHtml(capital(fecha.toLocaleDateString('es-CL', { weekday: 'long', day: 'numeric', month: 'long' })))}${esProxima ? ' <em>Próxima</em>' : ''}</p>
                                <p><span class="pv-rol-chip ${claseTurno(g)}">${TURNO_ROL(g)}</span> ${escapeHtml(rol)}${g.horario ? ` <small>${escapeHtml(g.horario)}</small>` : ''}</p>
                            </div>
                            <div class="pv-rol-estado">${pill}</div>
                        </li>`;
                    }).join('')}</ul>
                </section>`;
        }).join('');
    }

    function renderMiniRol() {
        const caja = document.getElementById('pvMiniRol');
        const d = rolCache && rolCache[0];
        if (!d) {
            caja.innerHTML = '<h2>Mis guardias del mes</h2><div class="pv-asis-total"><span>No disponible por ahora</span></div>';
            return;
        }
        const ahora = new Date();
        const hoy = `${ahora.getFullYear()}-${String(ahora.getMonth() + 1).padStart(2, '0')}-${String(ahora.getDate()).padStart(2, '0')}`;
        const proxima = rolCache.flatMap((m) => [...m.guardias, ...m.reemplazos]).filter((g) => g.fecha >= hoy)
            .sort((a, b) => (a.fecha + a.turno).localeCompare(b.fecha + b.turno))[0];
        const detalle = [`guardia${d.fin_de_semana === 1 ? '' : 's'} de fin de semana en ${nombreMes(d)}`];
        if (d.cuota != null) detalle.push(`tu cuota es ${d.cuota}`);
        caja.innerHTML = `
            <h2>Mis guardias del mes</h2>
            <div class="pv-asis-total"><b>Cantidad: ${d.fin_de_semana}</b><span>${detalle.join(' · ')}</span></div>
            ${proxima ? `<p class="pv-rol-prox">Próxima: <b>${escapeHtml(fechaCorta(proxima.fecha))}</b>, ${TURNO_ROL(proxima).toLowerCase()}</p>` : ''}
            <a class="pv-btn is-sec is-full" href="#guardias">Ver mi rol</a>`;
    }

    function ubicacionActual() {
        return new Promise((resolve, reject) => {
            if (!navigator.geolocation) { reject(new Error('Tu navegador no permite saber la ubicación')); return; }
            navigator.geolocation.getCurrentPosition(resolve, (e) => reject(new Error(e.code === 1
                ? 'Necesitamos tu ubicación para comprobar que estás en el cuartel. Permítela en el navegador y vuelve a intentar'
                : 'No se pudo obtener tu ubicación. Activa el GPS y vuelve a intentar')), { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
        });
    }

    async function marcarGuardia(boton) {
        const [fecha, turno, rol, posicion] = boton.dataset.marcar.split('|');
        const aviso = document.getElementById('pvRolAviso');
        aviso.className = 'pv-msg';
        aviso.textContent = 'Buscando tu ubicación…';
        boton.disabled = true;
        try {
            const pos = await ubicacionActual();
            await request('/api/portal/rol-guardias/marcar/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value },
                body: JSON.stringify({
                    fecha, turno, rol, posicion: Number(posicion),
                    latitud: pos.coords.latitude, longitud: pos.coords.longitude, precision: pos.coords.accuracy,
                }),
            });
            await loadRol();
            aviso.className = 'pv-msg is-ok';
            aviso.textContent = 'Listo, quedó marcada. El Teniente Cuarto la confirmará.';
        } catch (err) {
            boton.disabled = false;
            aviso.className = 'pv-msg is-error';
            aviso.textContent = err.message;
        }
    }

    async function loadRol() {
        const hoy = new Date();
        const siguiente = new Date(hoy.getFullYear(), hoy.getMonth() + 1, 1);
        try {
            rolCache = await Promise.all([
                request('/api/portal/rol-guardias/'),
                request(`/api/portal/rol-guardias/?anio=${siguiente.getFullYear()}&mes=${siguiente.getMonth() + 1}`),
            ]);
        } catch {
            rolCache = null;
        }
        renderRol();
        renderMiniRol();
    }

    function renderInicio() {
        if (!dashboardCache) return;
        const total = deudasTotales().total;
        document.getElementById('pvMiniFinanzas').innerHTML = `
            <h2>Mis finanzas</h2>
            <div class="pv-asis-total"><b>${money(total)}</b><span>${total ? 'pendiente de pago' : 'Estás al día'}</span></div>
            <a class="pv-btn ${total ? 'is-pri' : 'is-sec'} is-full" href="#finanzas">${total ? 'Ver y pagar' : 'Ver mis pagos'}</a>`;

        const a = asistenciasCache;
        document.getElementById('pvMiniAsistencia').innerHTML = `
            <h2>Mi asistencia</h2>
            ${a && a.total_eventos
                ? `<div class="pv-asis-total"><b>${a.porcentaje}%</b><span>${a.asistidas} de ${a.total_eventos} actividades en ${a.anio}</span></div>`
                : `<div class="pv-asis-total"><span>${a ? `Sin actividades registradas en ${a.anio}` : 'No disponible por ahora'}</span></div>`}
            <a class="pv-btn is-sec is-full" href="#asistencias">Ver detalle</a>`;

        const actividad = [
            ...((a && a.ultimas) || []).map((u) => ({
                fecha: u.fecha, titulo: `Asististe a: ${u.tipo}`, detalle: u.descripcion,
            })),
            ...((guardiasCache && guardiasCache.guardias) || []).filter((g) => g.mi_rol).map((g) => ({
                fecha: g.fecha, titulo: `Estuviste de guardia: ${g.tipo}`, detalle: g.mi_rol,
            })),
            ...(dashboardCache.grupos_solicitud || []).filter((g) => g.fecha_pago).map((g) => {
                const [label, clase] = ESTADO_PV[g.estado] || [g.estado_label, ''];
                return {
                    fecha: g.fecha_pago, titulo: `Enviaste un pago de ${money(g.monto_total)}`,
                    detalle: capital(resumirItems(g.items).join(' · ')), pill: `<span class="pv-pill ${clase}">${escapeHtml(label)}</span>`,
                };
            }),
        ].sort((x, y) => y.fecha.localeCompare(x.fecha)).slice(0, 15);

        renderList('pvActividad', actividad,
            '<div class="pv-vacio">Aquí irán apareciendo tus guardias, asistencias y pagos.</div>',
            (i) => `
                <article class="pv-post">
                    <div>
                        <b>${escapeHtml(i.titulo)}</b>
                        ${i.detalle ? `<p>${escapeHtml(i.detalle)}</p>` : ''}
                        <time datetime="${i.fecha}">${fechaCorta(i.fecha)}</time>
                    </div>
                    ${i.pill || ''}
                </article>`);
    }

    async function loadDashboard() {
        const auth = await request('/api/portal/auth/check/');
        if (!auth.authenticated) {
            window.location.href = '/portal/';
            return;
        }

        const data = await request('/api/portal/dashboard/');
        dashboardCache = data.dashboard;
        renderPerfil(data.dashboard.usuario);
        document.getElementById('portalAvisoClave').hidden = !data.dashboard.usuario.must_change_password;

        renderHistorial(data.dashboard.grupos_solicitud || []);

        const cuentaSelect = document.getElementById('cuenta_bancaria_destino_id');
        cuentaSelect.innerHTML = '<option value="">Seleccione cuenta destino</option>' + data.dashboard.cuentas_bancarias.map((item) =>
            `<option value="${item.id}">${item.nombre} · ${item.banco} · ${item.numero_cuenta || 'sin número'}</option>`
        ).join('');

        renderCarrito();
        renderInicio();
    }

    async function loadAsistencias(anio) {
        const cont = document.getElementById('pvAsistencias');
        const sel = document.getElementById('pvAsisAnio');
        if (!cont) return;
        try {
            const d = await request('/api/portal/asistencias/' + (anio ? `?anio=${anio}` : ''));
            if (!anio) asistenciasCache = d;
            sel.innerHTML = d.anios.map((a) => `<option value="${a}"${a === d.anio ? ' selected' : ''}>${a}</option>`).join('');
            if (!d.total_eventos) {
                cont.innerHTML = `<div class="pv-vacio">No hay actividades registradas en ${d.anio}.</div>`;
                return;
            }
            const filas = d.por_tipo.map((t) => `
                <li><span>${escapeHtml(t.tipo)}</span><b>${t.asistidas} de ${t.total}</b><em>${t.porcentaje}%</em>
                    <i class="pv-barra"><i style="width:${t.porcentaje}%"></i></i></li>`).join('');
            const ultimas = d.ultimas.length
                ? `<h3>Últimas asistencias</h3><ul class="pv-asis-ult">${d.ultimas.map((u) => {
                    const [y, m, dd] = u.fecha.split('-');
                    return `<li><span>${dd}/${m}/${y}</span>${escapeHtml(u.tipo)}${u.descripcion ? ' · ' + escapeHtml(u.descripcion) : ''}</li>`;
                }).join('')}</ul>`
                : '';
            cont.innerHTML = `
                <div class="pv-asis-total"><b>${d.porcentaje}%</b><span>${d.asistidas} de ${d.total_eventos} actividades en ${d.anio}</span></div>
                <ul class="pv-asis-tipos">${filas}</ul>
                ${ultimas}`;
        } catch (err) {
            cont.innerHTML = `<div class="pv-vacio">${escapeHtml(err.message)}</div>`;
        }
    }

    // ==================== GUARDIAS ====================
    let guardiasCache = null;
    let voluntariosGuardia = [];
    const seleccionGuardia = { a_cargo: [], conductores: [], voluntarios: [] };

    const sinTildes = (t) => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
    const etiquetaPersona = (p) => (p.clave ? `${p.clave} · ${p.nombre}` : p.nombre);

    function renderSelector(campo) {
        const caja = document.querySelector(`[data-selector="${campo}"]`);
        const elegidos = seleccionGuardia[campo];
        caja.querySelector('.pv-chips').innerHTML = elegidos.map((id) => {
            const p = voluntariosGuardia.find((v) => v.id === id);
            return p ? `<span class="pv-chip">${escapeHtml(etiquetaPersona(p))}<button type="button" data-quitar="${id}" aria-label="Quitar a ${escapeHtml(p.nombre)}">×</button></span>` : '';
        }).join('');

        const texto = sinTildes(caja.querySelector('input').value.trim());
        const opciones = texto
            ? voluntariosGuardia.filter((v) => !elegidos.includes(v.id) && sinTildes(etiquetaPersona(v)).includes(texto)).slice(0, 6)
            : [];
        caja.querySelector('.pv-opciones').innerHTML = opciones.length
            ? opciones.map((v) => `<button type="button" data-elegir="${v.id}">${escapeHtml(etiquetaPersona(v))}</button>`).join('')
            : (texto ? '<p>Nadie coincide con esa búsqueda.</p>' : '');
    }

    function elegirPersona(campo, id) {
        // "A cargo" es una sola persona; quien tiene otro rol no se repite como voluntario
        seleccionGuardia[campo] = campo === 'a_cargo' ? [id] : [...seleccionGuardia[campo], id];
        if (campo === 'voluntarios') {
            seleccionGuardia.a_cargo = seleccionGuardia.a_cargo.filter((v) => v !== id);
            seleccionGuardia.conductores = seleccionGuardia.conductores.filter((v) => v !== id);
        } else {
            seleccionGuardia.voluntarios = seleccionGuardia.voluntarios.filter((v) => v !== id);
        }
        document.querySelector(`[data-selector="${campo}"] input`).value = '';
        Object.keys(seleccionGuardia).forEach(renderSelector);
    }

    function reiniciarGuardia() {
        const form = document.getElementById('guardiaForm');
        form.reset();
        const ahora = new Date();
        const dos = (n) => String(n).padStart(2, '0');
        form.fecha.value = `${ahora.getFullYear()}-${dos(ahora.getMonth() + 1)}-${dos(ahora.getDate())}`;
        form.hora.value = `${dos(ahora.getHours())}:${dos(ahora.getMinutes())}`;
        // Quien registra normalmente está de guardia
        const yo = dashboardCache && dashboardCache.usuario.voluntario.id;
        seleccionGuardia.a_cargo = [];
        seleccionGuardia.conductores = [];
        seleccionGuardia.voluntarios = voluntariosGuardia.some((v) => v.id === yo) ? [yo] : [];
        Object.keys(seleccionGuardia).forEach(renderSelector);
    }

    function renderGuardias() {
        const d = guardiasCache;
        const delRol = d.del_rol || 0;
        document.getElementById('pvGuardiasTotal').innerHTML = `<b>${d.total_anio}</b><span>guardia${d.total_anio === 1 ? '' : 's'} en ${d.anio}${delRol ? ` · incluye ${delRol} del rol confirmada${delRol === 1 ? '' : 's'} por el Teniente Cuarto` : ''}</span>`;
        const nombres = (lista) => lista.map((p) => escapeHtml(etiquetaPersona(p))).join('<br>');
        renderList('pvGuardias', d.guardias,
            delRol
                ? '<div class="pv-vacio">No has registrado guardias con el formulario. Las del rol están arriba, en <b>Mi rol de guardias</b>.</div>'
                : '<div class="pv-vacio">Aún no apareces en ninguna guardia registrada.</div>',
            (g) => `
                <details class="pv-guardia">
                    <summary>
                        <span><b>${escapeHtml(g.tipo)}</b><small>${fechaCorta(g.fecha)}, ${g.hora}</small></span>
                        <span class="pv-pill is-expirada">${g.mi_rol || 'La registraste'}</span>
                    </summary>
                    <dl>
                        <dt>A cargo</dt><dd>${nombres([g.a_cargo])}</dd>
                        ${g.conductores.length ? `<dt>Conductores</dt><dd>${nombres(g.conductores)}</dd>` : ''}
                        ${g.voluntarios.length ? `<dt>Voluntarios</dt><dd>${nombres(g.voluntarios)}</dd>` : ''}
                        ${g.observaciones ? `<dt>Observaciones</dt><dd class="pv-obs">${escapeHtml(g.observaciones)}</dd>` : ''}
                        ${g.registrada_por ? `<dt>Registró</dt><dd>${escapeHtml(g.registrada_por)}</dd>` : ''}
                    </dl>
                    <div class="pv-guardia-acc">
                        <button type="button" class="pv-btn is-sec" data-compartir="${g.id}">Compartir imagen</button>
                        ${g.puede_borrar ? `<button type="button" class="pv-btn is-ghost" data-borrar="${g.id}">Borrar</button>` : ''}
                    </div>
                </details>`);
    }

    async function loadGuardias() {
        try {
            guardiasCache = await request('/api/portal/guardias/');
            renderGuardias();
        } catch (err) {
            document.getElementById('pvGuardias').innerHTML = `<div class="pv-vacio">${escapeHtml(err.message)}</div>`;
        }
    }

    function cortarTexto(ctx, texto, ancho) {
        return texto.split('\n').flatMap((parrafo) => {
            const lineas = [''];
            parrafo.split(/\s+/).forEach((palabra) => {
                const prueba = `${lineas[lineas.length - 1]} ${palabra}`.trim();
                if (ctx.measureText(prueba).width <= ancho || !lineas[lineas.length - 1]) lineas[lineas.length - 1] = prueba;
                else lineas.push(palabra);
            });
            return lineas;
        });
    }

    async function imagenGuardia(g) {
        const logo = new Image();
        logo.src = document.getElementById('guardiaForm').dataset.logo;
        await logo.decode().catch(() => {});

        const ANCHO = 1000, MARGEN = 48, COL = 250, LINEA = 36;
        const canvas = document.createElement('canvas');
        const ctx = canvas.getContext('2d');
        const fuente = '26px Arial, sans-serif';
        ctx.font = fuente;
        const lista = (personas) => personas.map(etiquetaPersona).join('\n') || 'Sin registrar';
        const filas = [
            ['A cargo', etiquetaPersona(g.a_cargo)], ['Conductor/es', lista(g.conductores)],
            ['Voluntarios', lista(g.voluntarios)], ['Observaciones', g.observaciones || 'Sin observaciones'],
        ].map(([titulo, texto]) => [titulo, cortarTexto(ctx, texto, ANCHO - MARGEN * 2 - COL)]);

        const CABECERA = 220;
        canvas.width = ANCHO;
        canvas.height = CABECERA + filas.reduce((s, [, l]) => s + l.length * LINEA + 36, 0) + 24;
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#a3121f';
        ctx.fillRect(0, 0, ANCHO, CABECERA - 20);
        if (logo.naturalWidth) ctx.drawImage(logo, MARGEN, 22, 156 * logo.naturalWidth / logo.naturalHeight, 156);
        ctx.fillStyle = '#fff';
        ctx.textBaseline = 'top';
        ctx.font = 'bold 44px Arial, sans-serif';
        ctx.fillText(g.tipo, 220, 34);
        ctx.font = '26px Arial, sans-serif';
        ctx.fillText('Sexta Compañía · Bomberos de Puerto Montt', 220, 92);
        ctx.fillText(`${fechaCorta(g.fecha)}, ${g.hora}`, 220, 130);

        let y = CABECERA;
        filas.forEach(([titulo, lineas]) => {
            ctx.fillStyle = '#555';
            ctx.font = 'bold 26px Arial, sans-serif';
            ctx.fillText(titulo, MARGEN, y + 10);
            ctx.fillStyle = '#111';
            ctx.font = fuente;
            lineas.forEach((l, i) => ctx.fillText(l, MARGEN + COL, y + 10 + i * LINEA));
            y += lineas.length * LINEA + 36;
            ctx.fillStyle = '#ddd';
            ctx.fillRect(MARGEN, y - 12, ANCHO - MARGEN * 2, 2);
        });
        return new Promise((ok) => canvas.toBlob(ok, 'image/png'));
    }

    async function compartirGuardia(g) {
        const blob = await imagenGuardia(g);
        const archivo = new File([blob], `guardia_${g.fecha}_${g.id}.png`, { type: 'image/png' });
        if (window.matchMedia('(pointer: coarse)').matches && navigator.canShare && navigator.canShare({ files: [archivo] })) {
            try {
                await navigator.share({ files: [archivo], title: g.tipo });
                return;
            } catch (err) {
                if (err.name === 'AbortError') return;
            }
        }
        const enlace = document.createElement('a');
        enlace.href = URL.createObjectURL(blob);
        enlace.download = archivo.name;
        enlace.click();
        setTimeout(() => URL.revokeObjectURL(enlace.href), 5000);
    }

    async function initGuardias() {
        const form = document.getElementById('guardiaForm');
        const error = document.getElementById('guardiaError');
        const ok = document.getElementById('guardiaOk');

        document.querySelectorAll('[data-selector]').forEach((caja) => {
            const campo = caja.dataset.selector;
            const input = caja.querySelector('input');
            input.addEventListener('input', () => renderSelector(campo));
            input.addEventListener('keydown', (e) => {
                if (e.key !== 'Enter') return;
                e.preventDefault();
                const primera = caja.querySelector('[data-elegir]');
                if (primera) primera.click();
            });
            caja.addEventListener('click', (e) => {
                const elegir = e.target.closest('[data-elegir]');
                const quitar = e.target.closest('[data-quitar]');
                if (elegir) { elegirPersona(campo, Number(elegir.dataset.elegir)); input.focus(); }
                if (quitar) {
                    seleccionGuardia[campo] = seleccionGuardia[campo].filter((id) => id !== Number(quitar.dataset.quitar));
                    renderSelector(campo);
                }
            });
        });

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            error.textContent = '';
            ok.textContent = '';
            if (!seleccionGuardia.a_cargo.length) { error.textContent = 'Selecciona quién está a cargo.'; return; }
            const boton = form.querySelector('[type="submit"]');
            boton.disabled = true;
            try {
                await request('/api/portal/guardias/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        tipo: form.tipo.value, fecha: form.fecha.value, hora: form.hora.value,
                        a_cargo: seleccionGuardia.a_cargo[0], conductores: seleccionGuardia.conductores,
                        voluntarios: seleccionGuardia.voluntarios, observaciones: form.observaciones.value,
                    }),
                });
                reiniciarGuardia();
                ok.textContent = 'Guardia registrada. Ábrela en "Mis guardias" para compartir la imagen.';
                await loadGuardias();
                renderInicio();
            } catch (err) {
                error.textContent = err.message;
            } finally {
                boton.disabled = false;
            }
        });

        document.getElementById('pvGuardias').addEventListener('click', async (e) => {
            const compartir = e.target.closest('[data-compartir]');
            const borrar = e.target.closest('[data-borrar]');
            if (compartir) compartirGuardia(guardiasCache.guardias.find((g) => g.id === Number(compartir.dataset.compartir)));
            if (borrar && confirm('¿Borrar esta guardia? Desaparecerá del perfil de todos los que participaron.')) {
                try {
                    await request(`/api/portal/guardias/${borrar.dataset.borrar}/`, { method: 'DELETE' });
                    await loadGuardias();
                    renderInicio();
                } catch (err) {
                    alert(err.message);
                }
            }
        });

        try {
            voluntariosGuardia = (await request('/api/portal/guardias/voluntarios/')).voluntarios;
        } catch (err) {
            error.textContent = 'No se pudo cargar la lista de voluntarios. Recarga la página.';
        }
        reiniciarGuardia();
    }

    async function initPanel() {
        const panel = document.getElementById('portalPanel');
        if (!panel) return;

        bindDashboardActions();
        window.addEventListener('hashchange', aplicarTab);
        aplicarTab();
        await Promise.all([loadAsistencias(), loadDashboard(), loadGuardias(), loadRol()]);
        document.getElementById('pvRol').addEventListener('click', (e) => {
            const boton = e.target.closest('[data-marcar]');
            if (boton) marcarGuardia(boton);
        });
        renderInicio();
        initGuardias();
        document.getElementById('pvAsisAnio').addEventListener('change', (e) => loadAsistencias(e.target.value));

        document.getElementById('solicitudForm').addEventListener('submit', async (event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const error = document.getElementById('solicitudError');
            const ok = document.getElementById('solicitudOk');
            error.textContent = '';

            if (!carrito.length) {
                error.textContent = 'Agrega al menos un item al carrito.';
                return;
            }

            const formData = new FormData(form);
            formData.set('items', JSON.stringify(carrito));

            try {
                await request('/api/portal/solicitudes/grupo/', {
                    method: 'POST',
                    body: formData,
                });
                ok.textContent = 'Solicitud enviada correctamente.';
                form.reset();
                carrito = [];
                renderCarrito();
                await loadDashboard();
            } catch (err) {
                error.textContent = err.message;
            }
        });
    }

    async function initCambiarClave() {
        const form = document.getElementById('passwordForm');
        if (!form || document.getElementById('portalPanel')) return;

        const auth = await request('/api/portal/auth/check/');
        if (!auth.authenticated) {
            window.location.href = '/portal/';
            return;
        }

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            const msg = document.getElementById('passwordMsg');
            msg.className = 'form-msg';
            msg.textContent = '';
            try {
                await request('/api/portal/auth/change-password/', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        current_password: form.current_password.value,
                        new_password: form.new_password.value,
                    })
                });
                msg.className = 'form-msg form-ok';
                msg.textContent = 'Contraseña actualizada. Volviendo al panel...';
                setTimeout(() => { window.location.href = '/portal/panel/'; }, 1200);
            } catch (err) {
                msg.className = 'form-msg form-error';
                msg.textContent = err.message;
            }
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        initLogin();
        initPanel();
        initCambiarClave();
    });
})();
