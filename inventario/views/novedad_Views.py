from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_POST

from inventario.models import Novedad


@login_required
@require_POST
def marcar_novedad_vista(request, id):
    novedad = get_object_or_404(Novedad, id=id, activa=True)
    novedad.vista_por.add(request.user)
    return JsonResponse({"estado": "ok"})