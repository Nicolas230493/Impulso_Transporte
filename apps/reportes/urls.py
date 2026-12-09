from django.urls import path

from . import views

app_name = "reportes"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("api/dashboard/resumen/", views.api_resumen, name="api_resumen"),
    path("api/dashboard/serie-semanal/", views.api_serie_semanal, name="api_serie"),
    path("reportes/", views.indice, name="indice"),
    path("reportes/<str:codigo>/", views.exportar, name="exportar"),
]
