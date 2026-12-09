from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("salud/", core_views.salud, name="salud"),
    path("archivos/<uuid:uuid>/", core_views.descargar_archivo, name="archivo"),
    path("", include("apps.cuentas.urls")),
    path("", include("apps.reportes.urls")),
    path("", include("apps.ciudadanos.urls")),
    path("", include("apps.examenes.urls")),
    path("", include("apps.pagos.urls")),
    path("", include("apps.licencias.urls")),
    path("", include("apps.tramites.urls")),
    path("", include("apps.turnos.urls")),
    path("", include("apps.catalogos.urls")),
    path("", include("apps.auditoria.urls")),
]

# El admin nativo de Django no se monta (§10.10): toda la administración pasa por /admin-sistema/.

handler403 = "apps.core.views.error_403"
handler404 = "apps.core.views.error_404"
handler500 = "apps.core.views.error_500"
