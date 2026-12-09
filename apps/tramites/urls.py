from django.urls import path

from . import views

app_name = "tramites"

urlpatterns = [
    path("tramites/", views.lista, name="lista"),
    path("tramites/nuevo/", views.nuevo, name="nuevo"),
    path("tramites/<str:numero>/", views.detalle, name="detalle"),
    path("tramites/<str:numero>/editar/", views.editar, name="editar"),
    path("tramites/<str:numero>/estado/", views.cambiar_estado, name="estado"),
    path("tramites/<str:numero>/autorizar/", views.autorizar, name="autorizar"),
    path("tramites/<str:numero>/rechazar/", views.rechazar, name="rechazar"),
    path("tramites/<str:numero>/anular/", views.anular, name="anular"),
    path("tramites/<str:numero>/historial/", views.historial, name="historial"),
    path("tramites/<str:numero>/comprobante.pdf", views.comprobante, name="comprobante"),
    path("tramites/<str:numero>/documentos/<int:pk>/subir/", views.documento_subir, name="doc_subir"),
    path("tramites/<str:numero>/documentos/<int:pk>/verificar/", views.documento_verificar, name="doc_verificar"),
    path("tramites/<str:numero>/documentos/<int:pk>/rechazar/", views.documento_rechazar, name="doc_rechazar"),
    path("tramites/<str:numero>/documentos/<int:pk>/no-aplica/", views.documento_no_aplica, name="doc_no_aplica"),
]
