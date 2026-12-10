from django.utils import timezone as django_timezone
import json
from django.views import View
from django.shortcuts import render, get_object_or_404, redirect
from django.http import HttpResponse, JsonResponse
from django.db.models import Q
from django.template.loader import render_to_string
from inventario.models import ClienteCredito
from inventario.models.movimientoCredito_modelo import MovimientoCredito
from inventario.models.producto_modelo import Producto
from inventario.services.credito_service import CreditoService
from xhtml2pdf import pisa
from datetime import datetime, timedelta
from django.db.models import ProtectedError
from django.contrib import messages




def buscar_clientes_credito_ajax(request):
    """Búsqueda AJAX de clientes de crédito, usada desde el punto de venta."""
    q = request.GET.get('q', '').strip()
    clientes = ClienteCredito.objects.filter(activo=True)
    if q:
        clientes = clientes.filter(Q(nombre__icontains=q) | Q(contacto__icontains=q))
    clientes = clientes.order_by('nombre')[:20]

    data = [{'id': c.id, 'nombre': c.nombre, 'contacto': c.contacto} for c in clientes]
    return JsonResponse({'clientes': data})




class ClientesCreditoListView(View):
    """Lista de clientes con su saldo actual."""
    def get(self, request):
        clientes_con_saldo = CreditoService.clientes_con_resumen()  # ya viene ordenado por mayor deuda
        deudores = [item for item in clientes_con_saldo if item['saldo'] > 0]

        return render(request, 'credito/cliente_lista.html', {
            'titulo': 'Clientes de Crédito',
            'clientes_con_saldo': clientes_con_saldo,
            # Solo suma lo que sí te deben; un cliente con saldo a favor no reduce la deuda de los demás
            'total_general': sum(item['saldo'] for item in deudores),
            'num_deudores': len(deudores),
            'num_clientes': len(clientes_con_saldo),
            'mayor_deudor': deudores[0] if deudores else None,
        })

    def post(self, request):
        """Crea o edita un cliente, según si llega cliente_id."""
        cliente_id = request.POST.get('cliente_id')
        nombre = request.POST.get('nombre', '').strip()
        telefono = request.POST.get('telefono', '')
        notas = request.POST.get('notas', '')

        if not nombre:
            messages.error(request, 'El nombre es obligatorio.')
            return redirect('inventario:clientes_credito_lista')

        # Verifica si ya existe otro cliente con ese nombre (excluyendo el actual si es edición)
        existe = ClienteCredito.objects.filter(nombre__iexact=nombre)
        if cliente_id:
            existe = existe.exclude(id=cliente_id)

        if existe.exists():
            messages.error(request, f'Ya existe un cliente registrado con el nombre "{nombre}".')
            return redirect('inventario:clientes_credito_lista')

        if cliente_id:
            # Modo EDITAR
            cliente = get_object_or_404(ClienteCredito, id=cliente_id)
            cliente.nombre = nombre
            cliente.telefono = telefono
            cliente.notas = notas
            cliente.save()
        else:
            # Modo CREAR
            ClienteCredito.objects.create(
                nombre=nombre, telefono=telefono, notas=notas
            )

        return redirect('inventario:clientes_credito_lista')

def registrar_movimiento_credito(request, cliente_id):
    if request.method != "POST":
        return JsonResponse({'estado': 'error', 'mensaje': 'Método no permitido'})

    try:
        data = json.loads(request.body)
        tipo = data.get('tipo')
        monto = float(data.get('monto'))
        concepto = data.get('concepto', '')
        productos = data.get('productos', [])

        if monto <= 0:
            return JsonResponse({'estado': 'error', 'mensaje': 'El monto debe ser mayor a cero.'})

        if tipo == 'CARGO':
            CreditoService.registrar_cargo(
                cliente_id=cliente_id, monto=monto, concepto=concepto,
                usuario=request.user if request.user.is_authenticated else None,
                productos=productos,
            )
        elif tipo == 'ABONO':
            CreditoService.registrar_abono(
                cliente_id=cliente_id, monto=monto, concepto=concepto,
                usuario=request.user if request.user.is_authenticated else None,
            )
        else:
            return JsonResponse({'estado': 'error', 'mensaje': 'Tipo inválido'})

        return JsonResponse({'estado': 'ok'})
    except Exception as e:
        return JsonResponse({'estado': 'error', 'mensaje': str(e)})
    

def cancelar_movimiento_credito(request, movimiento_id):
    if request.method != "POST":
        return JsonResponse({'estado': 'error', 'mensaje': 'Método no permitido'})

    try:
        CreditoService.cancelar_movimiento(movimiento_id)
        return JsonResponse({'estado': 'ok'})
    except Exception as e:
        return JsonResponse({'estado': 'error', 'mensaje': str(e)})


MOVIMIENTOS_POR_PAGINA = 25


def paginar_movimientos(request, movimientos):
    """Parte la lista de movimientos en páginas para no pintar todo el historial de golpe.
    Devuelve (página, parámetros GET sin 'pagina' para armar los enlaces)."""
    from django.core.paginator import Paginator

    pagina = Paginator(movimientos, MOVIMIENTOS_POR_PAGINA).get_page(request.GET.get('pagina'))
    params = request.GET.copy()
    params.pop('pagina', None)
    return pagina, params.urlencode()


class DetalleClienteCreditoView(View):
    def get(self, request, cliente_id):
        cliente = get_object_or_404(ClienteCredito, id=cliente_id)

        mes_str = request.GET.get('mes', '')
        fecha_inicio_str = request.GET.get('fecha_inicio')
        fecha_fin_str = request.GET.get('fecha_fin')
        mostrar_cancelados = request.GET.get('cancelados') == '1'

        try:
            if mes_str:
                # Un mes completo (YYYY-MM) tiene prioridad sobre Desde/Hasta
                fecha_inicio = datetime.strptime(mes_str, '%Y-%m').date()
                fecha_fin = (fecha_inicio.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
                fecha_inicio_str, fecha_fin_str = fecha_inicio.isoformat(), fecha_fin.isoformat()
            else:
                fecha_inicio = datetime.strptime(fecha_inicio_str, '%Y-%m-%d').date() if fecha_inicio_str else None
                fecha_fin = datetime.strptime(fecha_fin_str, '%Y-%m-%d').date() if fecha_fin_str else None
        except ValueError:
            # Fecha o mes mal escrito en la URL: se muestra todo el historial en vez de dar error 500
            mes_str = ''
            fecha_inicio = fecha_fin = None
            fecha_inicio_str = fecha_fin_str = None

        resultado = CreditoService.historial_por_periodo(cliente, fecha_inicio, fecha_fin)
        movimientos = list(reversed(resultado['movimientos']))  # más reciente primero
        vigentes = [m for m in movimientos if not m['cancelado']]
        num_cancelados = len(movimientos) - len(vigentes)
        if not mostrar_cancelados:
            movimientos = vigentes

        # Resumen del periodo elegido (se calcula siempre al momento, nunca se guarda)
        filtrando = bool(fecha_inicio or fecha_fin)
        resumen_periodo = None
        if filtrando:
            resumen_periodo = {
                'saldo_inicial': resultado['saldo_inicial'],
                'cargos': sum((m['cargo'] or 0) for m in vigentes),
                'abonos': sum((m['abono'] or 0) for m in vigentes),
                'saldo_final': resultado['saldo_final'],
            }

        pagina, params_pagina = paginar_movimientos(request, movimientos)

        return render(request, 'credito/cliente_detalle.html', {
            'titulo': 'Detalle de Cliente',
            'cliente': cliente,
            'movimientos': pagina.object_list,
            'pagina': pagina,
            'params_pagina': params_pagina,
            'saldo_actual': CreditoService.calcular_saldo(cliente),
            'resumen': CreditoService.resumen_cliente(cliente),
            'saldo_inicial_periodo': resultado['saldo_inicial'],
            'fecha_inicio': fecha_inicio_str,
            'fecha_fin': fecha_fin_str,
            'fecha_inicio_obj': fecha_inicio,
            'fecha_fin_obj': fecha_fin,
            'filtrando': filtrando,
            'resumen_periodo': resumen_periodo,
            'meses': CreditoService.meses_con_movimientos(cliente),
            'mes_seleccionado': mes_str,
            'mostrar_cancelados': mostrar_cancelados,
            'num_cancelados': num_cancelados,
        })
        
     

def EliminarClienteAjax(request, pk):
    if request.method == "POST":
        #cliente manda a llamar a la funcion y busca el cliente con el id que se le pasa, si no lo encuentra manda un error 404
        cliente = get_object_or_404(ClienteCredito, pk=pk)
        # Los movimientos se borran en CASCADA con el cliente (no lanza ProtectedError),
        # así que hay que revisarlo aquí para no perder el historial de crédito.
        if cliente.movimientos.exists():
            return JsonResponse({
                "estado": "error",
                "mensaje": "No se puede eliminar porque el cliente ya tiene movimientos de crédito.",
            })
        try:
            # Intenta eliminar el cliente de la base de datos.
            cliente.delete()
            return JsonResponse({"estado": "ok"})
        except ProtectedError:
            return JsonResponse(
                {
                    "estado": "error",
                    "mensaje": "No se puede eliminar porque el cliente ya tiene transacciones.",
                }
            )
            
def nota_movimiento_credito_pdf(request, movimiento_id):
    movimiento = get_object_or_404(MovimientoCredito, id=movimiento_id)
    conceptos = movimiento.productos_json or []

    for item in conceptos:
        item['subtotal'] = float(item.get('cantidad', 0)) * float(item.get('precio', 0))

    # Calcula el alto del ticket según cuántas líneas de concepto tenga
    altura_base_mm = 60  # encabezado + folio + total + pie de página
    altura_por_concepto_mm = 7  # cada línea de concepto ocupa aprox esto
    altura_mm = altura_base_mm + (len(conceptos) * altura_por_concepto_mm)
    altura_mm = max(altura_mm, 80)  # nunca menos de 80mm, por si acaso

    html = render_to_string('credito/nota_credito_pdf.html', {
        'movimiento': movimiento,
        'cliente': movimiento.cliente,
        'conceptos': conceptos,
        'altura_mm': altura_mm,
    })

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="nota_{movimiento.id}.pdf"'
    pisa.CreatePDF(html, dest=response)
    return response

# ===== Funciones que ARMAN el PDF (reciben el cliente ya encontrado) =====

def generar_pdf_corte_saldo(cliente):
    """Arma el PDF tipo 'corte': solo los conceptos que aún no se han pagado."""
    lineas_pendientes = CreditoService.lineas_pendientes(cliente)
    saldo_actual = CreditoService.calcular_saldo(cliente)

    html = render_to_string('credito/corte_saldo_pdf.html', {
        'cliente': cliente,
        'lineas': lineas_pendientes,
        'saldo_actual': saldo_actual,
        'fecha_generacion': django_timezone.localtime(),
    })

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="corte_{cliente.nombre}.pdf"'
    pisa.CreatePDF(html, dest=response)
    return response


def generar_pdf_detalle_credito(cliente):
    """Arma el PDF con el historial completo de un cliente."""
    movimientos = CreditoService.historial_con_saldo(cliente)
    saldo_actual = CreditoService.calcular_saldo(cliente)
    movimientos = [m for m in movimientos if not m['cancelado']]

    html = render_to_string('credito/cliente_detalle_pdf.html', {
        'cliente': cliente,
        'movimientos': movimientos,
        'saldo_actual': saldo_actual,
        'fecha_generacion': django_timezone.localtime(),
    })

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="credito_{cliente.nombre}.pdf"'
    pisa.CreatePDF(html, dest=response)
    return response


# ===== Vistas del ADMINISTRADOR (buscan al cliente por el id de la URL) =====

def corte_saldo_cliente_pdf(request, cliente_id):
    cliente = get_object_or_404(ClienteCredito, id=cliente_id)
    return generar_pdf_corte_saldo(cliente)


def detalle_cliente_credito_pdf(request, cliente_id):
    cliente = get_object_or_404(ClienteCredito, id=cliente_id)
    return generar_pdf_detalle_credito(cliente)
def obtener_movimiento_credito(request, movimiento_id):
    """Devuelve los datos de un movimiento de crédito en formato JSON."""
    movimiento = get_object_or_404(MovimientoCredito, id=movimiento_id)
    data = {
        'id': movimiento.id,
        'tipo': movimiento.tipo,
        'monto': float(movimiento.monto),
        'concepto': movimiento.concepto or '',
        'fecha': movimiento.fecha.strftime('%Y-%m-%d %H:%M:%S'),
        'cancelado': movimiento.cancelado,
        'productos': movimiento.productos_json or [],
    }
    return JsonResponse({'estado': 'ok', 'movimiento': data})

def editar_movimiento_credito(request, movimiento_id):
    if request.method != "POST":
        return JsonResponse({'estado': 'error', 'mensaje': 'Método no permitido'})
    
    try:
        data = json.loads(request.body)
        monto = float(data.get('monto'))
        concepto = data.get('concepto', '')
        productos = data.get('productos', [])

        if monto <= 0:
            return JsonResponse({'estado': 'error', 'mensaje': 'El monto debe ser mayor a cero.'})

        CreditoService.editar_cargo(movimiento_id, monto, concepto, productos)
        return JsonResponse({'estado': 'ok'})
    except Exception as e:
        return JsonResponse({'estado': 'error', 'mensaje': str(e)})