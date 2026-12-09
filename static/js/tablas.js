/* Configuración común de DataTables para todo el sistema:
   textos en español y la columna "Acciones" sin ordenar ni buscar. */
(function ($) {
  if (!$ || !$.fn || !$.fn.dataTable) return;

  $.extend(true, $.fn.dataTable.defaults, {
    pageLength: 25,
    lengthMenu: [10, 25, 50, 100],
    autoWidth: false,
    columnDefs: [{ targets: "no-orden", orderable: false, searchable: false }],
    language: {
      search: "",
      searchPlaceholder: "Buscar...",
      lengthMenu: "Mostrar _MENU_",
      info: "_START_ a _END_ de _TOTAL_ registros",
      infoEmpty: "Sin registros",
      infoFiltered: "(de _MAX_ en total)",
      zeroRecords: "No se encontraron resultados",
      emptyTable: "No hay registros todavía",
      paginate: { first: "Primero", last: "Último", next: "Siguiente", previous: "Anterior" },
    },
  });
})(window.jQuery);
