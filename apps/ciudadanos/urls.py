from django.urls import path

from . import views

app_name = "ciudadanos"

urlpatterns = [
    path("ciudadanos/", views.lista, name="lista"),
    path("ciudadanos/nuevo/", views.nuevo, name="nuevo"),
    path("ciudadanos/<uuid:uuid>/", views.detalle, name="detalle"),
    path("ciudadanos/<uuid:uuid>/editar/", views.editar, name="editar"),
    path("ciudadanos/<uuid:uuid>/informe.pdf", views.informe_acceso, name="informe"),
    path("api/ciudadanos/buscar/", views.api_buscar, name="api_buscar"),
]
