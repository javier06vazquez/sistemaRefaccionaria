// Borradores en localStorage: guarda lo que el usuario va escribiendo para que no se
// pierda si cierra la pestaña o se le va la luz, y muestra un aviso claro al recuperarlo.
const Borrador = (function () {
  const DIAS_VIGENCIA = 7; // un borrador más viejo que esto se tira solo

  function guardar(clave, datos) {
    try {
      localStorage.setItem(clave, JSON.stringify({ v: 2, fecha: Date.now(), datos: datos }));
    } catch (e) {}
  }

  // Devuelve { datos, fecha } o null. Acepta también el formato viejo (solo los datos).
  function info(clave) {
    try {
      const crudo = JSON.parse(localStorage.getItem(clave));
      if (crudo == null) return null;
      if (crudo && crudo.v === 2) {
        if (Date.now() - crudo.fecha > DIAS_VIGENCIA * 864e5) {
          borrar(clave);
          return null;
        }
        return { datos: crudo.datos, fecha: crudo.fecha };
      }
      return { datos: crudo, fecha: null };
    } catch (e) {
      return null;
    }
  }

  function leer(clave) {
    const i = info(clave);
    return i ? (i.datos ?? null) : null;
  }

  function borrar(clave) {
    try { localStorage.removeItem(clave); } catch (e) {}
  }

  // "hace 5 minutos", "ayer a las 18:30", etc.
  function hace(fecha) {
    if (!fecha) return '';
    const seg = Math.round((Date.now() - fecha) / 1000);
    if (seg < 60) return 'hace un momento';
    const min = Math.round(seg / 60);
    if (min < 60) return `hace ${min} minuto${min === 1 ? '' : 's'}`;
    const d = new Date(fecha);
    const hora = d.toLocaleTimeString('es-MX', { hour: '2-digit', minute: '2-digit' });
    const hoy = new Date();
    const ayer = new Date(); ayer.setDate(hoy.getDate() - 1);
    if (d.toDateString() === hoy.toDateString()) return `hoy a las ${hora}`;
    if (d.toDateString() === ayer.toDateString()) return `ayer a las ${hora}`;
    return `el ${d.toLocaleDateString('es-MX', { day: '2-digit', month: 'short' })} a las ${hora}`;
  }

  function escapar(texto) {
    const div = document.createElement('div');
    div.textContent = texto == null ? '' : String(texto);
    return div.innerHTML;
  }

  // Pregunta antes de tirar el borrador. Usa SweetAlert si está cargado.
  function confirmarDescarte(mensaje) {
    const texto = mensaje || 'Lo que escribiste y no guardaste se va a borrar. Esto no se puede deshacer.';
    if (window.Swal) {
      return Swal.fire({
        title: '¿Descartar lo que no guardaste?',
        text: texto,
        icon: 'warning',
        showCancelButton: true,
        confirmButtonText: 'Sí, descartar',
        cancelButtonText: 'No, conservarlo',
        confirmButtonColor: '#D32F2F',
        cancelButtonColor: '#64748B',
        reverseButtons: true,
        focusCancel: true,
      }).then((r) => r.isConfirmed);
    }
    return Promise.resolve(window.confirm(texto));
  }

  // Muestra un aviso (no se va solo) arriba del contenedor dado.
  // opciones: { titulo, detalle, fecha, onDescartar, mensajeConfirmar }
  function mostrarAviso(contenedor, opciones) {
    if (typeof contenedor === 'string') contenedor = document.getElementById(contenedor);
    if (!contenedor) return null;
    quitarAviso(contenedor);
    const o = opciones || {};

    const aviso = document.createElement('div');
    aviso.className = 'aviso-borrador';
    aviso.setAttribute('role', 'status');
    aviso.innerHTML = `
      <div class="aviso-borrador-icono"><i class="fas fa-history"></i></div>
      <div class="aviso-borrador-texto">
        <strong>${escapar(o.titulo || 'Recuperamos lo que no guardaste')}</strong>
        <span>${escapar(o.detalle || '')}${o.fecha ? ` · ${escapar(hace(o.fecha))}` : ''}.
        Aún no está guardado.</span>
      </div>
      <div class="aviso-borrador-acciones">
        <button type="button" class="btn btn-sm btn-outline-secondary" data-accion="descartar">
          <i class="fas fa-trash-alt mr-1"></i>Descartar
        </button>
        <button type="button" class="btn btn-sm btn-primary" data-accion="seguir">
          <i class="fas fa-check mr-1"></i>Seguir editando
        </button>
      </div>`;

    aviso.querySelector('[data-accion="seguir"]').addEventListener('click', () => aviso.remove());
    aviso.querySelector('[data-accion="descartar"]').addEventListener('click', () => {
      confirmarDescarte(o.mensajeConfirmar).then((ok) => {
        if (!ok) return;
        aviso.remove();
        if (typeof o.onDescartar === 'function') o.onDescartar();
      });
    });

    contenedor.prepend(aviso);
    return aviso;
  }

  function quitarAviso(contenedor) {
    if (typeof contenedor === 'string') contenedor = document.getElementById(contenedor);
    if (!contenedor) return;
    contenedor.querySelectorAll(':scope > .aviso-borrador').forEach((a) => a.remove());
  }

  return { guardar, leer, info, borrar, hace, confirmarDescarte, mostrarAviso, quitarAviso };
})();
