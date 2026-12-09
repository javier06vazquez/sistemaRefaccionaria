"""Historial de cambios de precio de los productos.

No necesita tabla propia: el modelo Producto ya guarda una copia de cada
cambio con django-simple-history (Producto.historia). Aquí se comparan las
versiones consecutivas de cada producto y solo se reportan las que cambiaron
algún precio. Los cambios de stock (ventas, entradas) se ignoran.
"""
from decimal import Decimal

from django.contrib.auth.models import User

from inventario.models import Producto

CAMPOS_PRECIO = {
    'venta': ('precio_venta', 'Precio venta'),
    'compra': ('precio_compra', 'Costo'),
    'mayoreo': ('precio_mayoreo', 'Precio mayoreo'),
}


def _porcentaje(anterior, nuevo):
    if not anterior:
        return None
    return ((nuevo - anterior) / anterior * 100).quantize(Decimal('0.1'))


class PrecioService:

    @staticmethod
    def historial(producto_id=None, desde=None, hasta=None, campo=None, direccion=None):
        """
        Lista de cambios de precio, del más reciente al más antiguo.

        producto_id: solo ese producto.
        desde / hasta: fechas (date) inclusivas.
        campo: 'venta', 'compra' o 'mayoreo' (None = todos).
        direccion: 'sube' o 'baja' (None = ambas).
        """
        campos = {campo: CAMPOS_PRECIO[campo]} if campo in CAMPOS_PRECIO else CAMPOS_PRECIO
        nombres_campo = [c for c, _ in campos.values()]

        versiones = Producto.historia.model.objects.all()
        if producto_id:
            versiones = versiones.filter(id=producto_id)
        if hasta:
            # Lo anterior a "desde" se necesita para comparar, así que solo se recorta el final.
            versiones = versiones.filter(history_date__date__lte=hasta)
        # history_id es consecutivo: respeta el orden real en que se guardaron los cambios
        versiones = versiones.order_by('id', 'history_id').values(
            'id', 'history_date', 'history_user_id', *nombres_campo
        ).iterator(chunk_size=2000)

        cambios = []
        anterior = None
        for v in versiones:
            if anterior is None or anterior['id'] != v['id']:
                anterior = v  # primera versión del producto: es el alta, no un cambio
                continue
            if not desde or v['history_date'].date() >= desde:
                for clave, (nombre, etiqueta) in campos.items():
                    antes, ahora = anterior[nombre], v[nombre]
                    if antes == ahora:
                        continue
                    if antes is not None and ahora is not None:
                        sentido = 'sube' if ahora > antes else 'baja'
                    else:
                        sentido = 'nuevo' if antes is None else 'quitado'
                    if direccion and sentido != direccion:
                        continue
                    diferencia = (ahora - antes) if antes is not None and ahora is not None else None
                    cambios.append({
                        'fecha': v['history_date'],
                        'producto_id': v['id'],
                        'campo': clave,
                        'etiqueta': etiqueta,
                        'anterior': antes,
                        'nuevo': ahora,
                        'diferencia': diferencia,
                        'diferencia_abs': abs(diferencia) if diferencia is not None else None,
                        'porcentaje': _porcentaje(antes, ahora) if antes is not None and ahora is not None else None,
                        'direccion': sentido,
                        'usuario_id': v['history_user_id'],
                    })
            anterior = v

        cambios.sort(key=lambda c: c['fecha'], reverse=True)

        # Nombres actuales de productos y usuarios en dos consultas
        productos = {
            p.id: p for p in Producto.objects.select_related('marca')
            .filter(id__in={c['producto_id'] for c in cambios})
        }
        usuarios = dict(
            User.objects.filter(id__in={c['usuario_id'] for c in cambios if c['usuario_id']})
            .values_list('id', 'username')
        )
        for c in cambios:
            c['producto'] = productos.get(c['producto_id'])
            c['usuario'] = usuarios.get(c['usuario_id'])
        return cambios
