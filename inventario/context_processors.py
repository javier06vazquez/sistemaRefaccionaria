from inventario.models import Novedad


def novedad_actual(request):
    """Pone la novedad más reciente en todas las plantillas."""
    if not request.user.is_authenticated:
        return {}

    novedad = Novedad.objects.filter(activa=True).first()
    if novedad is None:
        return {}

    es_cliente = hasattr(request.user, "cliente_credito")
    texto = novedad.contenido_cliente if es_cliente else novedad.contenido

    if not texto:
        return {}

    ya_la_vio = novedad.vista_por.filter(id=request.user.id).exists()

    return {
        "novedad": novedad,
        "novedad_texto": texto,
        "novedad_es_nueva": not ya_la_vio,
    }