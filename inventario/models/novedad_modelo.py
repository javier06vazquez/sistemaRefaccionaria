from django.contrib.auth.models import User
from django.db import models


class Novedad(models.Model):
    titulo = models.CharField(max_length=150)
    contenido = models.TextField(help_text="Texto que verán los trabajadores.")
    contenido_cliente = models.TextField(
        blank=True,
        help_text="Texto para clientes del portal. Si lo dejas vacío, a ellos no se les muestra.",
    )
    activa = models.BooleanField(default=True)
    fecha = models.DateTimeField(auto_now_add=True)
    vista_por = models.ManyToManyField(
        User, blank=True, related_name="novedades_vistas"
    )

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "Novedad"
        verbose_name_plural = "Novedades"

    def __str__(self):
        return self.titulo
