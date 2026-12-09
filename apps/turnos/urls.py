from django.urls import path

from . import views

app_name = "turnos"

urlpatterns = [
    path("turnos/", views.agenda_dia, name="agenda"),
    path("turnos/nuevo/", views.nuevo, name="nuevo"),
    path("turnos/<int:pk>/estado/", views.cambiar_estado, name="estado"),
    path("turnos/<int:pk>/reprogramar/", views.reprogramar, name="reprogramar"),
    path("turnos/ausentes-lote/", views.ausentes_lote, name="ausentes_lote"),
    path("api/turnos/disponibilidad/", views.api_disponibilidad, name="api_disponibilidad"),
]
