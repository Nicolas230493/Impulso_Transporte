from django.urls import path

from . import views

app_name = "licencias"

urlpatterns = [
    path("tramites/<str:numero>/licencia/", views.registrar, name="registrar"),
    path("licencias/historica/nueva/", views.historica, name="historica"),
    path("licencias/", views.lista, name="lista"),
    path("licencias/proximas-a-vencer/", views.proximas, name="proximas"),
    path("licencias/<int:pk>/entrega/", views.entrega, name="entrega"),
    path("licencias/<int:pk>/entrega/constancia.pdf", views.constancia, name="constancia"),
]
