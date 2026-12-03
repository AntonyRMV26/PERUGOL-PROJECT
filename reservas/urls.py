from django.contrib.auth import views as auth_views
from django.urls import path

from . import views, views_cobros, views_operaciones
from .forms import AccesoForm

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("acceso/", auth_views.LoginView.as_view(
        authentication_form=AccesoForm, template_name="reservas/acceso.html",
        redirect_authenticated_user=True,
    ), name="login"),
    path("salir/", auth_views.LogoutView.as_view(), name="logout"),
    path("agenda/", views.agenda, name="agenda"),
    path("agenda/semana/", views.agenda_semanal, name="agenda_semanal"),
    path("reservas/nueva/", views.nueva_reserva, name="nueva_reserva"),
    path("reservas/disponibilidad/", views.disponibilidad, name="disponibilidad"),
    path("reservas/<int:pk>/", views.detalle, name="detalle"),
    path("reservas/<int:pk>/cambiar/<str:accion>/", views_operaciones.cambiar_reserva, name="cambiar_reserva"),
    path("reservas/<int:pk>/pagos/nuevo/", views_cobros.nuevo_pago, name="nuevo_pago"),
    path("reservas/<int:pk>/fijar-importe/", views_cobros.fijar_importe, name="fijar_importe"),
    path("pagos/", views_cobros.pagos, name="pagos"),
    path("cierre-diario/", views_operaciones.cierre_diario, name="cierre_diario"),
    path("configuracion/", views.configuracion, name="configuracion"),
    path("configuracion/canchas/", views.canchas, name="canchas"),
    path("configuracion/tarifas/", views_cobros.tarifas, name="tarifas"),
    path("configuracion/tarifas/<int:pk>/", views_cobros.guardar_tarifa, name="guardar_tarifa"),
]
