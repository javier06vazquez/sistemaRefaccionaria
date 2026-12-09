from django.db import transaction
from django.db.models import Sum, Max, Q, Value, DecimalField
from django.db.models.functions import Coalesce
from inventario.models import ClienteCredito, MovimientoCredito, Producto
from decimal import Decimal, InvalidOperation

_CERO = Value(Decimal('0'), output_field=DecimalField(max_digits=14, decimal_places=2))


def _conceptos_con_subtotal(productos, nombres_producto=None):
    """
    Copia los conceptos de un cargo agregando 'subtotal' (cantidad x precio) para mostrarlos en tabla.
    nombres_producto: {producto_id: nombre}, para las ventas a crédito antiguas que se guardaron
    solo con producto_id y sin 'concepto'.
    """
    resultado = []
    for item in productos or []:
        fila = dict(item)  # copia: no se toca el JSON guardado en el movimiento
        if not str(fila.get('concepto') or '').strip():
            fila['concepto'] = (nombres_producto or {}).get(fila.get('producto_id')) or 'Producto sin nombre'
        try:
            fila['subtotal'] = Decimal(str(item.get('cantidad') or 0)) * Decimal(str(item.get('precio') or 0))
        except (InvalidOperation, TypeError):
            fila['subtotal'] = None
        resultado.append(fila)
    return resultado


def _anotar_resumen(queryset):
    """Agrega a cada cliente sus totales y fechas clave (ignora cancelados), en una sola consulta."""
    vivos = Q(movimientos__cancelado=False)
    return queryset.annotate(
        total_cargado=Coalesce(Sum('movimientos__monto', filter=vivos & Q(movimientos__tipo='CARGO')), _CERO),
        total_abonado=Coalesce(Sum('movimientos__monto', filter=vivos & Q(movimientos__tipo='ABONO')), _CERO),
        ultimo_pago=Max('movimientos__fecha', filter=vivos & Q(movimientos__tipo='ABONO')),
        ultimo_movimiento=Max('movimientos__fecha', filter=vivos),
    )


class CreditoService:

    @staticmethod
    def clientes_con_resumen():
        """
        Clientes activos con saldo, totales y último pago, ordenados por mayor deuda.
        Devuelve una lista de dicts: {cliente, saldo, total_cargado, total_abonado, ultimo_pago, ultimo_movimiento}
        """
        clientes = _anotar_resumen(ClienteCredito.objects.filter(activo=True))
        resultado = [
            {
                'cliente': c,
                'saldo': c.total_cargado - c.total_abonado,
                'total_cargado': c.total_cargado,
                'total_abonado': c.total_abonado,
                'ultimo_pago': c.ultimo_pago,
                'ultimo_movimiento': c.ultimo_movimiento,
            }
            for c in clientes
        ]
        resultado.sort(key=lambda item: (-item['saldo'], item['cliente'].nombre.lower()))
        return resultado

    @staticmethod
    def resumen_cliente(cliente):
        """Totales de un cliente para las tarjetas del detalle (ignora cancelados)."""
        c = _anotar_resumen(ClienteCredito.objects.filter(id=cliente.id)).get()
        ultimo_abono = (
            MovimientoCredito.objects.filter(cliente=cliente, tipo='ABONO', cancelado=False)
            .order_by('-fecha').first()
        )
        return {
            'total_cargado': c.total_cargado,
            'total_abonado': c.total_abonado,
            'ultimo_pago': ultimo_abono.fecha if ultimo_abono else None,
            'ultimo_pago_monto': ultimo_abono.monto if ultimo_abono else None,
        }

    @staticmethod
    def calcular_saldo(cliente):
        """Saldo positivo = el cliente te debe. Ignora movimientos cancelados."""
        cargos = MovimientoCredito.objects.filter(
            cliente=cliente, tipo='CARGO', cancelado=False
        ).aggregate(t=Sum('monto'))['t'] or 0
        abonos = MovimientoCredito.objects.filter(
            cliente=cliente, tipo='ABONO', cancelado=False
        ).aggregate(t=Sum('monto'))['t'] or 0
        return cargos - abonos

    @staticmethod
    def registrar_cargo(cliente_id, monto, concepto='', usuario=None, productos=None):
        """
        productos (opcional): lista de dicts [{producto_id, cantidad, precio}, ...]
        Se guarda directo en el campo productos_json del propio movimiento,
        para poder regresar el stock si se cancela después.
        """
        cliente = ClienteCredito.objects.get(id=cliente_id)
        return MovimientoCredito.objects.create(
            cliente=cliente, tipo='CARGO', monto=monto, concepto=concepto, usuario=usuario,
            productos_json=productos or [],
        )
        
    
    
    @staticmethod
    def registrar_abono(cliente_id, monto, concepto='', usuario=None):
        cliente = ClienteCredito.objects.get(id=cliente_id)
        return MovimientoCredito.objects.create(
            cliente=cliente, tipo='ABONO', monto=monto, concepto=concepto, usuario=usuario,
        )

    @staticmethod
    @transaction.atomic
    def cancelar_movimiento(movimiento_id):
        """
        Marca un movimiento como cancelado (no se borra, conserva el rastro).
        Si es un CARGO con productos guardados en productos_json, regresa el stock.
        """
        movimiento = MovimientoCredito.objects.select_for_update().get(id=movimiento_id)

        if movimiento.cancelado:
            raise ValueError("Este movimiento ya estaba cancelado.")
        
        if movimiento.tipo == 'CARGO' and movimiento.productos_json:
            for item in movimiento.productos_json:
                producto_id = item.get('producto_id')
                if producto_id and item.get('descontando_stock', True):
                    producto = Producto.objects.select_for_update().get(id=producto_id)
                    producto.stock += item.get('cantidad', 0)
                    producto.save()

        movimiento.cancelado = True
        movimiento.save()
        return movimiento
    
    
    @staticmethod
    def historial_con_saldo(cliente):
        movimientos = MovimientoCredito.objects.filter(cliente=cliente).order_by('fecha')
        saldo = 0
        resultado = []
        for m in movimientos:
            if not m.cancelado:
                saldo += m.monto if m.tipo == 'CARGO' else -m.monto
            resultado.append({
                'id': m.id,
                'fecha': m.fecha, 'tipo': m.tipo, 'concepto': m.concepto or '',
                'cargo': m.monto if m.tipo == 'CARGO' else None,
                'abono': m.monto if m.tipo == 'ABONO' else None,
                'saldo': saldo, 'usuario': m.usuario,
                'cancelado': m.cancelado,
                'productos': m.productos_json,   # 👈 agregar esta línea en ambas funciones

                
            })
        return resultado

    @staticmethod
    def historial_por_periodo(cliente, fecha_inicio=None, fecha_fin=None):
        """
        Calcula el saldo que traía el cliente ANTES de fecha_inicio,
        y devuelve solo los movimientos DENTRO del rango, con su saldo
        corriendo desde ese punto.
        """
        todos = MovimientoCredito.objects.filter(cliente=cliente).order_by('fecha')

        saldo_inicial = 0
        movimientos_rango = []

        for m in todos:
            fecha_mov = m.fecha.date()

            if fecha_inicio and fecha_mov < fecha_inicio:
                if not m.cancelado:
                    saldo_inicial += m.monto if m.tipo == 'CARGO' else -m.monto
                continue

            if fecha_fin and fecha_mov > fecha_fin:
                continue

            movimientos_rango.append(m)

        # Nombres de producto para los conceptos guardados sin texto (una sola consulta)
        ids_sin_nombre = {
            item.get('producto_id')
            for m in movimientos_rango for item in (m.productos_json or [])
            if item.get('producto_id') and not str(item.get('concepto') or '').strip()
        }
        nombres = dict(Producto.objects.filter(id__in=ids_sin_nombre).values_list('id', 'nombre')) if ids_sin_nombre else {}

        saldo = saldo_inicial
        resultado = []
        for m in movimientos_rango:
            if not m.cancelado:
                saldo += m.monto if m.tipo == 'CARGO' else -m.monto
            resultado.append({
                'id': m.id, 'fecha': m.fecha, 'tipo': m.tipo, 'concepto': m.concepto or '',
                'cargo': m.monto if m.tipo == 'CARGO' else None,
                'abono': m.monto if m.tipo == 'ABONO' else None,
                'saldo': saldo, 'cancelado': m.cancelado,
                'productos': _conceptos_con_subtotal(m.productos_json, nombres),
            })

        return {'saldo_inicial': saldo_inicial, 'movimientos': resultado, 'saldo_final': saldo}

    @staticmethod
    def meses_con_movimientos(cliente):
        """Primer día de cada mes en que el cliente tuvo movimientos, del más reciente al más antiguo."""
        from django.db.models.functions import TruncMonth
        return list(
            MovimientoCredito.objects.filter(cliente=cliente)
            .annotate(mes=TruncMonth('fecha')).values_list('mes', flat=True)
            .distinct().order_by('-mes')
        )

    @staticmethod
    def saldo_total_todos_los_clientes():
        total = 0
        for cliente in ClienteCredito.objects.filter(activo=True):
            total += CreditoService.calcular_saldo(cliente)
        return total
    
    @staticmethod
    def lineas_pendientes(cliente):
        """
        Devuelve la lista de conceptos que aún no se han cubierto, aplicando
        los abonos contra los cargos más antiguos primero (FIFO).
        Si un cargo se paga parcialmente, se muestra con su monto restante.
        """
        movimientos = MovimientoCredito.objects.filter(
            cliente=cliente, cancelado=False
        ).order_by('fecha')

        lineas = []
        total_abonos = 0

        for m in movimientos:
            if m.tipo == 'ABONO':
                total_abonos += float(m.monto)
                continue

            # CARGO: si tiene detalle de productos, una línea por cada concepto;
            # si no, una sola línea usando el concepto/monto del movimiento.
            if m.productos_json:
                for item in m.productos_json:
                    cantidad = float(item.get('cantidad', 1))
                    precio = float(item.get('precio', 0))
                    subtotal = item.get('subtotal', cantidad * precio)
                    lineas.append({
                        'fecha': m.fecha,
                        'concepto': item.get('concepto', '—'),
                        'cantidad': cantidad,
                        'precio': precio,
                        'subtotal': float(subtotal),
                        'pendiente': float(subtotal),
                    })
            else:
                lineas.append({
                    'fecha': m.fecha,
                    'concepto': m.concepto or '—',
                    'cantidad': 1,
                    'precio': float(m.monto),
                    'subtotal': float(m.monto),
                    'pendiente': float(m.monto),
                })

        # Aplica los abonos contra las líneas más antiguas primero
        restante = total_abonos
        for linea in lineas:
            if restante <= 0:
                break
            aplicado = min(restante, linea['pendiente'])
            linea['pendiente'] -= aplicado
            restante -= aplicado

        # Solo devolvemos lo que sigue sin cubrirse
        pendientes = [l for l in lineas if l['pendiente'] > 0.009]
        return pendientes
    
    
    @staticmethod
    @transaction.atomic
    def editar_cargo(movimiento_id, monto, concepto='', producto=None):
        """ Edita un cargo existente (conceptos y montos). No permite editar cargos cancelados"""
        movimiento = MovimientoCredito.objects.select_for_update().get(id=movimiento_id)
        
        if movimiento.cancelado:
            raise ValueError("No se puede editar un cargo cancelado.")
        if movimiento.tipo != 'CARGO':
            raise ValueError("Solo se pueden editar cargos.")
        
        movimiento.monto = monto
        movimiento.concepto = concepto
        movimiento.productos_json = producto or []
        movimiento.save()
        return movimiento

    @staticmethod
    @transaction.atomic
    def editar_cargo_cliente(movimiento_id, cliente, cambios):
        """
        Edición desde el PORTAL: el cliente solo cambia concepto y cantidad.
        - cambios: lista [{concepto, cantidad}] en el MISMO orden que productos_json.
        - El precio SIEMPRE se toma de la base de datos.
        - No se pueden agregar ni quitar conceptos.
        - Conceptos del punto de venta (con producto_id) no cambian de cantidad.
        """
        movimiento = MovimientoCredito.objects.select_for_update().get(
            id=movimiento_id, cliente=cliente
        )

        if movimiento.cancelado:
            raise ValueError("No se puede editar un cargo cancelado.")
        if movimiento.tipo != 'CARGO':
            raise ValueError("Solo se pueden editar cargos.")

        originales = movimiento.productos_json or []
        if not originales:
            raise ValueError("Este cargo no tiene conceptos editables.")
        if not isinstance(cambios, list) or len(cambios) != len(originales):
            raise ValueError("No puedes agregar ni quitar conceptos.")

        nuevos = []
        total = Decimal("0")

        for original, cambio in zip(originales, cambios):
            concepto = str(cambio.get("concepto", "")).strip()[:200]
            if not concepto:
                raise ValueError("Ningún concepto puede quedar vacío.")

            try:
                cantidad = Decimal(str(cambio.get("cantidad")))
            except (InvalidOperation, TypeError):
                raise ValueError("Cantidad inválida.") from None
            if cantidad <= 0 or cantidad != cantidad.to_integral_value():
                raise ValueError("La cantidad debe ser un número entero mayor a cero.")

            cantidad_original = Decimal(str(original.get("cantidad", 0)))
            if original.get("producto_id") and cantidad != cantidad_original:
                raise ValueError(
                    f"La cantidad de '{original.get('concepto', '')}' no se puede cambiar "
                    "porque viene del punto de venta."
                )

            precio = Decimal(str(original.get("precio", 0)))   # 👈 de la BD, nunca del navegador
            subtotal = cantidad * precio

            item = dict(original)              # copia: conserva producto_id, marcas de stock, etc.
            item["concepto"] = concepto
            item["cantidad"] = int(cantidad)
            if "subtotal" in item:
                item["subtotal"] = float(subtotal)

            nuevos.append(item)
            total += subtotal

        movimiento.productos_json = nuevos
        movimiento.monto = total.quantize(Decimal("0.01"))
        movimiento.concepto = ", ".join(i["concepto"] for i in nuevos)
        movimiento.save()
        return movimiento