from django.urls import path

from . import views

app_name = "pagos"

urlpatterns = [
    path("tramites/<str:numero>/pagos/nuevo/", views.nuevo, name="nuevo"),
    path("pagos/<int:pk>/anular/", views.anular, name="anular"),
    path("pagos/", views.lista, name="lista"),
    path("api/aranceles/vigentes/", views.api_aranceles, name="api_aranceles"),
]
