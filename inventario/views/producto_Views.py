from datetime import datetime
from decimal import Decimal

from django import forms
from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.urls import reverse_lazy
from django.views import View
from django.shortcuts import render, get_object_or_404, redirect
from inventario.forms.producto_form import ProductoForm
from inventario.models.movimientoInventario_modelo import MovimientoInventario
from inventario.models.productoImagen_modelo import ProductoImagen
from inventario.models.producto_modelo import Producto
from django.views.generic.edit import CreateView, UpdateView
from django.db.models import F, ProtectedError
import openpyxl
from openpyxl.styles import Font, PatternFill
from django.http import HttpResponse
from inventario.models import Producto
from django.db.models import Q
from inventario.services.inventario_service import InventarioService, IVA
from inventario.services.precio_service import PrecioService


class ProductoListaView(View):
    def get(self, request):
        # marca y categoria en la misma consulta (antes era 1 consulta extra por cada producto)
        productos = Producto.objects.select_related("marca", "categoria")
        data = {
            "titulo": "Sistema de Inventario",
            "mensaje": "Bienvenido al sistema de inventario de refacciones.",
            "productos": productos,
        }
        return render(request, "producto/producto_lista.html", context=data)


class ProductoDetalleView(View):
    def get(self, request, id_producto):
        producto = get_object_or_404(
            Producto.objects.select_related(
                "marca", "categoria", "unidad_medida", "proveedor_principal", "contacto_proveedor"
            ),
            id=id_producto,
        )
        imagenes = list(producto.imagenes.order_by("-es_principal", "orden"))
        costo_con_iva = (
            (producto.precio_compra * (1 + IVA)).quantize(Decimal("0.01"))
            if producto.tiene_iva else producto.precio_compra
        )
        data = {
            "titulo": "Detalle del Producto",
            "producto": producto,
            "imagenes": imagenes,
            "imagen_principal": imagenes[0] if imagenes else None,
            "costo_con_iva": costo_con_iva,
            "ganancia": producto.precio_venta - costo_con_iva,
            "margen": producto.margen_ganancia,
            "valor_inventario": producto.precio_compra * producto.stock,
            "cambios_precio": PrecioService.historial(producto_id=producto.id)[:8],
            "ultimos_movimientos": producto.movimientos.select_related("usuario").order_by("-fecha")[:5],
        }
        return render(request, "producto/producto_detalle.html", context=data)


class HistorialPreciosView(View):
    """Cambios de precio (venta, costo, mayoreo): si subieron o bajaron, cuánto y quién."""

    def get(self, request):
        def fecha(param):
            try:
                return datetime.strptime(request.GET.get(param, ""), "%Y-%m-%d").date()
            except ValueError:
                return None

        desde, hasta = fecha("desde"), fecha("hasta")
        campo = request.GET.get("precio") or None
        direccion = request.GET.get("direccion") or None
        producto = None
        if request.GET.get("producto_id", "").isdigit():
            producto = Producto.objects.filter(id=request.GET["producto_id"]).first()

        cambios = PrecioService.historial(
            producto_id=producto.id if producto else None,
            desde=desde, hasta=hasta, campo=campo, direccion=direccion,
        )
        data = {
            "titulo": "Historial de precios",
            "mensaje": "Cada vez que cambia un precio queda registrado aquí.",
            "cambios": cambios,
            "producto": producto,
            "desde": request.GET.get("desde", ""),
            "hasta": request.GET.get("hasta", ""),
            "precio": campo or "",
            "direccion": direccion or "",
            "total_subidas": sum(1 for c in cambios if c["direccion"] == "sube"),
            "total_bajadas": sum(1 for c in cambios if c["direccion"] == "baja"),
            "total_productos": len({c["producto_id"] for c in cambios}),
        }
        return render(request, "producto/historial_precios.html", context=data)


class ImagenesProductoMixin:
    """Sube, elimina y marca la imagen principal del producto desde el formulario."""

    TAMANO_MAXIMO = 5 * 1024 * 1024  # 5 MB por imagen

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        producto = getattr(self, "object", None)
        context["imagenes"] = (
            producto.imagenes.order_by("-es_principal", "orden") if producto and producto.pk else []
        )
        return context

    def _validar_imagenes(self, form):
        validador = forms.ImageField()
        archivos = []
        for archivo in self.request.FILES.getlist("imagenes"):
            if archivo.size > self.TAMANO_MAXIMO:
                form.add_error(None, f'La imagen "{archivo.name}" pesa más de 5 MB.')
                continue
            try:
                archivos.append(validador.clean(archivo))
            except forms.ValidationError:
                form.add_error(None, f'"{archivo.name}" no es una imagen válida (usa JPG, PNG o WEBP).')
        return archivos

    def _guardar_imagenes(self, producto, archivos):
        quitar = producto.imagenes.filter(
            id__in=[i for i in self.request.POST.getlist("eliminar_imagen") if i.isdigit()]
        )
        for img in quitar:
            # El archivo se borra del disco solo si el guardado se confirma
            transaction.on_commit(lambda archivo=img.imagen: archivo.delete(save=False))
            img.delete()

        siguiente = (producto.imagenes.aggregate(m=Max("orden"))["m"] or 0) + 1
        nuevas = []
        for archivo in archivos:
            nuevas.append(ProductoImagen.objects.create(producto=producto, imagen=archivo, orden=siguiente))
            siguiente += 1

        principal = self.request.POST.get("imagen_principal", "")
        if principal.isdigit() and producto.imagenes.filter(id=principal).exists():
            producto.imagenes.update(es_principal=False)
            producto.imagenes.filter(id=principal).update(es_principal=True)
        elif not producto.imagenes.filter(es_principal=True).exists():
            primera = producto.imagenes.order_by("orden").first()
            if primera:
                primera.es_principal = True
                primera.save(update_fields=["es_principal"])

    def form_valid(self, form):
        archivos = self._validar_imagenes(form)
        if form.errors:
            return self.form_invalid(form)
        with transaction.atomic():
            response = super().form_valid(form)
            self._guardar_imagenes(self.object, archivos)
        return response


class ProductoCrearView(ImagenesProductoMixin, CreateView):
    model = Producto
    form_class = ProductoForm
    template_name = "producto/producto_crear.html"
    success_url = reverse_lazy("inventario:productoLista")

    def get_context_data(self, **kwargs):
            context = super().get_context_data(**kwargs)
            context["titulo"] = "Crear Producto"
            context["mensaje"] = "Completa el formulario para crear un nuevo producto"
            return context

    def form_valid(self, form):
        response = super().form_valid(
            form
        )  # el producto ya se guardó con su stock inicial
        if form.errors:
            return response

        stock_inicial = self.object.stock
        if stock_inicial > 0:
            # Solo registramos el movimiento para que quede en el Kardex,
            # SIN volver a sumar al stock (ya está guardado desde el formulario)
            MovimientoInventario.objects.create(
                producto=self.object,
                tipo="ENTRADA",
                cantidad=stock_inicial,
                motivo="AJUSTE",
                observaciones="Stock inicial al dar de alta el producto",
                usuario=(
                    self.request.user if self.request.user.is_authenticated else None
                ),
            )
        return response


class ProductoEditarView(ImagenesProductoMixin, UpdateView):
    model = Producto
    form_class = ProductoForm
    template_name = "producto/producto_crear.html"
    success_url = "/producto/producto_lista/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["titulo"] = "Editar Producto"
        context["mensaje"] = f"{self.object.codigo} · {self.object.nombre}"
        return context


def EliminarProductoAjax(request, pk):
    if request.method == "POST":
        producto = get_object_or_404(Producto, pk=pk)
        try:
            producto.delete()
            return JsonResponse({"estado": "ok"})
        except ProtectedError:
            return JsonResponse(
                {
                    "estado": "error",
                    "mensaje": "No se puede eliminar porque el producto ya fue vendido.",
                }
            )

def ExportarProdutosExcel(request):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Productos"

    encabezados = [
        "Código", "Nombre", "Marca", "Stock", "Estado", "Precio Compra", "Precio Venta"
    ]
    ws.append(encabezados)

    for col_num, _ in enumerate(encabezados, 1):
        celda = ws.cell(row=1, column=col_num)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")

    # Filtra según lo que se esté buscando en la tabla
    q = request.GET.get('q', '').strip()
    productos = Producto.objects.select_related(
        "categoria", "marca", "proveedor_principal"
    ).all()

    if q:
        productos = productos.filter(
            Q(codigo__icontains=q) | Q(nombre__icontains=q) |
            Q(marca__nombre__icontains=q) | Q(categoria__nombre__icontains=q)
        )

    for p in productos:
        ws.append([
            p.codigo,
            p.nombre,
            p.marca.nombre,
            p.stock,
            p.estado,
            float(p.precio_compra),
            float(p.precio_venta),
        ])

    for col in ws.columns:
        max_len = max(len(str(c.value)) for c in col if c.value is not None)
        ws.column_dimensions[col[0].column_letter].width = max_len + 3

    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    response["Content-Disposition"] = 'attachment; filename="productos.xlsx"'
    wb.save(response)
    return response

def buscar_productos_ajax(request):
    """
    Busca productos por código o nombre para los buscadores del sistema.
    GET /productos/buscar_ajax/?q=balata
    """
    q = request.GET.get('q', '').strip()

    productos = Producto.objects.select_related('marca').all()

    if q:
        for palabra in q.split():
            productos = productos.filter(
                Q(codigo__icontains=palabra)
                | Q(nombre__icontains=palabra)
                | Q(marca__nombre__icontains=palabra)
            )

    productos = productos.order_by('nombre')[:20]

    data = [
        {
            'id': p.id,
            'codigo': p.codigo,
            'nombre': p.nombre,
            'precio': float(p.precio_venta),
            'stock': p.stock,
            'marca': p.marca.nombre,
        }
        for p in productos
    ]
    return JsonResponse({'productos': data})


class AlertasStockView(View):
    def get(self, request):
        productos = Producto.objects.select_related('marca').filter(
            estado__in=['Agotado', 'Proximo Agotarse']
        ).order_by('estado', 'nombre')

        data = {
            "titulo": "Alertas de Stock",
            "productos": productos,
        }
        return render(request, "producto/alertas_stock.html", context=data)