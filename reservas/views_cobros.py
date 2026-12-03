from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .access import acceso_requerido
from .cobros import CobroInvalido, calcular_importe, con_importes, registrar_pago, resumen_reserva
from .forms import PagoForm, TarifaForm
from .models import CambioConfiguracion, Cancha, Reserva


@acceso_requerido
@require_GET
def pagos(request):
    reservas = con_importes(Reserva.objects.select_related("cancha").order_by("-fecha", "-inicio", "-pk"))
    filtro = request.GET.get("estado", "deudas")
    activas = reservas.filter(estado=Reserva.Estado.CONFIRMADA)
    filtros = {
        "deudas": activas.filter(importe__gt=F("abonos")),
        "pagadas": activas.filter(importe=F("abonos")),
        "sin_importe": activas.filter(importe__isnull=True),
        "revision": reservas.exclude(estado=Reserva.Estado.CONFIRMADA).filter(abonos__gt=0),
        "todas": reservas,
    }
    if filtro not in filtros:
        filtro = "deudas"
    pagina = Paginator(filtros[filtro], 20).get_page(request.GET.get("pagina"))
    filas = [(reserva, resumen_reserva(reserva)) for reserva in pagina]
    return render(request, "reservas/pagos.html", {"filas": filas, "pagina": pagina, "filtro": filtro})


@acceso_requerido
@require_http_methods(["GET", "POST"])
def nuevo_pago(request, pk):
    reserva = get_object_or_404(con_importes(Reserva.objects.select_related("cancha")), pk=pk)
    resumen = resumen_reserva(reserva)
    form = PagoForm(
        request.POST if request.method == "POST" else None,
        initial={"fecha": timezone.localdate(), "importe": resumen["saldo"]},
    )
    if request.method == "POST" and form.is_valid():
        try:
            creado = registrar_pago(pk, form.cleaned_data, request.user)
        except CobroInvalido as error:
            form.add_error(None, str(error))
            reserva = get_object_or_404(con_importes(Reserva.objects.select_related("cancha")), pk=pk)
            resumen = resumen_reserva(reserva)
        else:
            messages.success(request, "Pago registrado." if creado else "Este pago ya estaba registrado.")
            return redirect("detalle", pk=pk)
    return render(request, "reservas/nuevo_pago.html", {"reserva": reserva, "resumen": resumen, "form": form})


@acceso_requerido(administrador=True)
@require_GET
def tarifas(request):
    return render(request, "reservas/tarifas.html", {
        "filas": [
            (cancha, TarifaForm(prefix=f"cancha-{cancha.pk}", initial={"tarifa_hora": cancha.tarifa_hora}))
            for cancha in Cancha.objects.all()
        ],
    })


@acceso_requerido(administrador=True)
@require_POST
@transaction.atomic
def guardar_tarifa(request, pk):
    cancha = get_object_or_404(Cancha.objects.select_for_update(), pk=pk)
    form = TarifaForm(request.POST, prefix=f"cancha-{pk}")
    if not form.is_valid():
        return render(request, "reservas/tarifas.html", {"filas": [(cancha, form)]})
    nueva = form.cleaned_data["tarifa_hora"]
    anterior = cancha.tarifa_hora
    if anterior != nueva:
        cancha.tarifa_hora = nueva
        cancha.save(update_fields=["tarifa_hora"])
        CambioConfiguracion.objects.create(
            usuario=request.user,
            elemento=f"Tarifa · Cancha #{pk}",
            anterior=f"S/ {anterior:.2f}" if anterior is not None else "Por definir",
            actual=f"S/ {nueva:.2f}" if nueva is not None else "Por definir",
        )
    messages.success(request, "Tarifa guardada.")
    return redirect("tarifas")


@acceso_requerido(administrador=True)
@require_POST
@transaction.atomic
def fijar_importe(request, pk):
    cancha_id = get_object_or_404(Reserva.objects.only("cancha"), pk=pk).cancha_id
    cancha = get_object_or_404(Cancha.objects.select_for_update(), pk=cancha_id)
    reserva = get_object_or_404(Reserva.objects.select_for_update(), pk=pk)
    if reserva.estado != Reserva.Estado.CONFIRMADA:
        messages.info(request, "Solo puedes fijar el importe de una reserva activa.")
    elif reserva.importe is not None:
        messages.info(request, "Esta reserva ya tiene un importe fijado.")
    elif cancha.tarifa_hora is None:
        messages.info(request, "Configura primero la tarifa de esta cancha.")
    else:
        tarifa = cancha.tarifa_hora
        importe = calcular_importe(tarifa, reserva.inicio, reserva.fin)
        reserva.tarifa_hora_aplicada = tarifa
        reserva.importe = importe
        reserva.save(update_fields=["tarifa_hora_aplicada", "importe"])
        CambioConfiguracion.objects.create(
            usuario=request.user, elemento=f"Importe · Reserva #{pk}",
            anterior="Por definir", actual=f"S/ {importe:.2f} (S/ {tarifa:.2f} por hora)",
        )
        messages.success(request, "Importe de la reserva fijado.")
    return redirect("detalle", pk=pk)
