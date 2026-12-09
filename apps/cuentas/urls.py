from django.urls import path

from . import views

app_name = "cuentas"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("login/2fa/", views.login_2fa, name="login_2fa"),
    path("logout/", views.logout_view, name="logout"),
    path("cuenta/2fa/configurar/", views.configurar_2fa, name="configurar_2fa"),
    path("cuenta/password/", views.cambiar_password, name="cambiar_password"),
    path("admin-sistema/usuarios/", views.usuarios_lista, name="usuarios"),
    path("admin-sistema/usuarios/nuevo/", views.usuario_nuevo, name="usuario_nuevo"),
    path("admin-sistema/usuarios/<int:pk>/editar/", views.usuario_editar, name="usuario_editar"),
    path("admin-sistema/usuarios/<int:pk>/reset-password/", views.usuario_reset_password, name="usuario_reset_password"),
    path("admin-sistema/usuarios/<int:pk>/reset-2fa/", views.usuario_reset_2fa, name="usuario_reset_2fa"),
    path("admin-sistema/usuarios/<int:pk>/desactivar/", views.usuario_desactivar, name="usuario_desactivar"),
]
