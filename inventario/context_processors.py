from django.db.models import Exists, OuterRef

from inventario.models import Novedad

ROLES_TRABAJO = {"Bodega", "Mostrador", "Oficina", "Administrador"}
MAX_NOVEDADES = 15


def novedad_actual(request):
    """Pone en todas las plantillas las novedades que le tocan al usuario según su rol.

    - Administrador / superusuario: ve todas.
    - Trabajador (Bodega, Mostrador, Oficina): las dirigidas a su rol o a todos.
    - Cliente del portal sin rol de trabajo: solo las que tienen texto para clientes.
    """
    user = request.user
    if not user.is_authenticated:
        return {}

    grupos = set(user.groups.values_list("name", flat=True))
    es_admin = user.is_superuser or "Administrador" in grupos
    roles_trabajo = grupos & ROLES_TRABAJO
    es_solo_cliente = not es_admin and not roles_trabajo and hasattr(user, "cliente_credito")

    vistas = Novedad.vista_por.through.objects.filter(
        novedad_id=OuterRef("pk"), user_id=user.id
    )
    qs = (
        Novedad.objects.filter(activa=True)
        .annotate(ya_vista=Exists(vistas))
        .order_by("-fecha")
    )

    novedades = []
    for n in qs:
        if es_solo_cliente:
            texto = n.contenido_cliente
        elif es_admin or n.es_para(roles_trabajo):
            texto = n.contenido
        else:
            texto = ""
        if not texto:
            continue
        n.texto = texto
        novedades.append(n)
        if len(novedades) >= MAX_NOVEDADES:
            break

    sin_ver = [n for n in novedades if not n.ya_vista]

    return {
        "novedades": novedades,
        "novedades_sin_ver": len(sin_ver),
        "novedades_ids_sin_ver": ",".join(str(n.id) for n in sin_ver),
    }
