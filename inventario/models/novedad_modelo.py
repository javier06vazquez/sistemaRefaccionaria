from django.contrib.auth.models import User
from django.db import models


class Novedad(models.Model):
    # Roles de trabajo a los que se les puede dirigir una novedad.
    # Deben coincidir con los nombres de grupo que usa el middleware.
    ROLES = [
        ("Bodega", "Bodega"),
        ("Mostrador", "Mostrador"),
        ("Oficina", "Oficina"),
        ("Administrador", "Administrador"),
    ]

    titulo = models.CharField(max_length=150)
    contenido = models.TextField(help_text="Texto que verán los trabajadores.")
    contenido_cliente = models.TextField(
        blank=True,
        help_text="Texto para clientes del portal. Si lo dejas vacío, a ellos no se les muestra.",
    )
    roles = models.JSONField(
        default=list,
        blank=True,
        help_text="Roles que verán esta novedad. Si no marcas ninguno, la ven todos los trabajadores.",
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

    def es_para(self, roles_usuario):
        """True si la novedad va dirigida a alguno de los roles del usuario."""
        if not self.roles:
            return True
        return bool(set(self.roles) & set(roles_usuario))

    @property
    def roles_texto(self):
        return ", ".join(self.roles) if self.roles else "Todos"
