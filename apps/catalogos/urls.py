from django.urls import path

from . import views

app_name = "catalogos"

urlpatterns = [
    path("admin-sistema/catalogos/", views.indice, name="indice"),
    path("admin-sistema/catalogos/<str:modelo>/", views.lista, name="lista"),
    path("admin-sistema/catalogos/<str:modelo>/nuevo/", views.editar, name="nuevo"),
    path("admin-sistema/catalogos/<str:modelo>/<int:pk>/editar/", views.editar, name="editar"),
]
