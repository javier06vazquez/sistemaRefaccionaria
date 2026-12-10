import json
import logging

from django.http import Http404, JsonResponse
from django.shortcuts import render, get_object_or_404
from django.views.decorators.http import require_POST
from inventario.models import MovimientoCredito
from inventario.services.credito_service import CreditoService
from inventario.views.credito_Views import (
    generar_pdf_corte_saldo,
    generar_pdf_detalle_credito,
    paginar_movimientos,
)
logger = logging.getLogger(__name__)


def _cliente_de(request):
    """
    Devuelve el cliente de crédito de QUIEN INICIÓ SESIÓN.
    Nunca se toma un id de la URL: así un cliente no puede ver a otro.
    """
    cliente = getattr(request.user, "cliente_credito", None)
    if cliente is None:
        raise Http404("Este usuario no tiene una cuenta de crédito.")
    return cliente


def mi_credito(request):
    """Estado de cuenta del cliente que inició sesión."""
    if getattr(request.user, "cliente_credito", None) is None:
        # En lugar de un 404 técnico, un aviso claro
        return render(request, "errors/sin_permiso.html", {
            "titulo_error": "No tienes una cuenta de crédito",
            "mensaje_error": "Tu usuario no está ligado a ningún cliente de crédito. "
                             "Pide a la refaccionaria que te asigne tu cuenta.",
        }, status=403)
    cliente = _cliente_de(request)

    resultado = CreditoService.historial_por_periodo(cliente)
    movimientos = [m for m in reversed(resultado["movimientos"]) if not m["cancelado"]]
    pagina, params_pagina = paginar_movimientos(request, movimientos)

    return render(request, "credito/cliente_detalle.html", {
        "titulo": "Mi crédito",
        "cliente": cliente,
        "movimientos": pagina.object_list,
        "pagina": pagina,
        "params_pagina": params_pagina,
        "saldo_actual": CreditoService.calcular_saldo(cliente),
        "resumen": CreditoService.resumen_cliente(cliente),
        "es_portal": True,   # ← oculta lo que solo ve el administrador
    })


def mi_credito_registrar_cargo(request):
    """El cliente registra un cargo en SU PROPIA cuenta. Solo cargos, nunca abonos."""
    if request.method != "POST":
        return JsonResponse({"estado": "error", "mensaje": "Método no permitido"})

    cliente = _cliente_de(request)

    try:
        data = json.loads(request.body)
        monto = float(data.get("monto", 0))
        if monto <= 0:
            return JsonResponse({"estado": "error", "mensaje": "El monto debe ser mayor a cero."})

        CreditoService.registrar_cargo(
            cliente_id=cliente.id,          # ← de la sesión, NO del navegador
            monto=monto,
            concepto=data.get("concepto", ""),
            usuario=request.user,
            productos=data.get("productos", []),
        )
        return JsonResponse({"estado": "ok"})

    except (ValueError, json.JSONDecodeError):
        return JsonResponse({"estado": "error", "mensaje": "Los datos del cargo no son válidos."})
    except Exception:
        logger.exception("Error al registrar cargo desde el portal del cliente")
        return JsonResponse({"estado": "error", "mensaje": "Ocurrió un error. Intenta de nuevo."})
    
def mi_credito_pdf(request):
    cliente = _cliente_de(request)
    return generar_pdf_detalle_credito(cliente)


def mi_credito_corte(request):
    cliente = _cliente_de(request)
    return generar_pdf_corte_saldo(cliente)

def mi_credito_obtener_movimiento(request, id):
    """Datos de UN cargo del cliente, para llenar el modal de edición."""
    cliente = _cliente_de(request)
    movimiento = get_object_or_404(
        MovimientoCredito, id=id, cliente=cliente, tipo='CARGO', cancelado=False
    )
    productos = [
        {
            "concepto": item.get("concepto", ""),
            "cantidad": item.get("cantidad", 1),
            "precio": item.get("precio", 0),
            "bloqueado": bool(item.get("producto_id")),
        }
        for item in (movimiento.productos_json or [])
    ]
    return JsonResponse({"movimiento": {"id": movimiento.id, "productos": productos}})


@require_POST
def mi_credito_editar_movimiento(request, id):
    cliente = _cliente_de(request)
    try:
        data = json.loads(request.body)
        CreditoService.editar_cargo_cliente(
            movimiento_id=id,
            cliente=cliente,
            cambios=data.get("productos"),
        )
        return JsonResponse({"estado": "ok"})
    except MovimientoCredito.DoesNotExist:
        return JsonResponse({"estado": "error", "mensaje": "Cargo no encontrado."}, status=404)
    except json.JSONDecodeError:
        return JsonResponse({"estado": "error", "mensaje": "Datos inválidos."}, status=400)
    except ValueError as e:
        return JsonResponse({"estado": "error", "mensaje": str(e)}, status=400)
    except Exception:
        logger.exception("Error al editar cargo desde el portal")
        return JsonResponse({"estado": "error", "mensaje": "Ocurrió un error inesperado."}, status=500)

