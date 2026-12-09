from django import forms
from django.contrib import admin

from inventario.models import Novedad


class NovedadForm(forms.ModelForm):
    roles = forms.MultipleChoiceField(
        choices=Novedad.ROLES,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Si no marcas ninguno, la ven todos los trabajadores.",
    )

    class Meta:
        model = Novedad
        fields = "__all__"


@admin.register(Novedad)
class NovedadAdmin(admin.ModelAdmin):
    form = NovedadForm
    list_display = ('titulo', 'para_roles', 'activa', 'total_vistas', 'fecha')
    list_filter = ('activa',)
    search_fields = ('titulo',)
    readonly_fields = ('fecha',)
    filter_horizontal = ('vista_por',)
    fields = ('titulo', 'roles', 'contenido', 'contenido_cliente', 'activa', 'fecha', 'vista_por')

    @admin.display(description='Para')
    def para_roles(self, obj):
        return obj.roles_texto

    @admin.display(description='Total de vistas')
    def total_vistas(self, obj):
        return obj.vista_por.count()
