from django.urls import path

from . import views

app_name = "examenes"

urlpatterns = [
    path("examenes/bandeja/", views.bandeja, name="bandeja"),
    path("tramites/<str:numero>/examenes/nuevo/", views.nuevo, name="nuevo"),
    path("examenes/<int:pk>/anular/", views.anular, name="anular"),
]
