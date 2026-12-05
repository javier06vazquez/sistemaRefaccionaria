from django.contrib import admin
from inventario.models import Novedad

@admin.register(Novedad)
class NovedadAdmin(admin.ModelAdmin):
    list_display = ('titulo', 'activa', 'total_vistas', 'fecha')
    list_filter = ('activa',)
    search_fields = ('titulo',)
    readonly_fields = ('fecha',)
    filter_horizontal = ('vista_por',)
    
    @admin.display(description='Total de vistas')
    def total_vistas(self, obj):
        return obj.vista_por.count()
    