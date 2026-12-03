from django.contrib import messages
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .access import acceso_requerido
from .cobros import CERO, con_importes, resumen_reserva
from .forms import CambioReservaForm, CotejoForm, FechaCierreForm, ReprogramacionForm
from .models import CambioReserva, Pago, Reserva
from .servicios import ReservaInvalida
from .servicios import cambiar_reserva as guardar_cambio


@acceso_requerido(administrador=True)
@require_http_methods(["GET", "POST"])
def cierre_diario(request):
    hoy = timezone.localdate()
    selector_fecha = FechaCierreForm(request.GET if "fecha" in request.GET else None, initial={"fecha": hoy})
    selector_fecha.fields["fecha"].widget.attrs["max"] = hoy.isoformat()
    if selector_fecha.is_bound and not selector_fecha.is_valid():
        return render(request, "reservas/cierre_diario.html", {"selector_fecha": selector_fecha}, status=400)
    fecha = selector_fecha.cleaned_data["fecha"] if selector_fecha.is_bound else hoy
    cobros = list(
        Pago.objects.filter(fecha=fecha)
        .select_related("reserva__cancha", "registrado_por")
        .order_by("registrado_en", "pk")
    )
    totales = {medio: CERO for medio in Pago.Medio.values}
    for pago in cobros:
        totales[pago.medio] += pago.importe

    reservas = con_importes(Reserva.objects.filter(fecha=fecha).select_related("cancha"), hasta=fecha)
    jornada = [(reserva, resumen_reserva(reserva)) for reserva in reservas]
    saldo_jornada = sum((resumen["saldo"] for _, resumen in jornada if resumen["saldo"] is not None), CERO)
    sin_importe = sum(
        reserva.importe is None and reserva.estado == Reserva.Estado.CONFIRMADA for reserva, _ in jornada
    )

    cotejo = CotejoForm(request.POST if request.method == "POST" else None)
    diferencias = []
    if cotejo.is_valid():
        for medio, etiqueta in Pago.Medio.choices:
            observado = cotejo.cleaned_data[medio]
            if observado is not None:
                diferencia = observado - totales[medio]
                diferencias.append((etiqueta, diferencia, abs(diferencia)))
        if not diferencias:
            cotejo.add_error(None, "Ingresa al menos un monto para comparar.")

    return render(request, "reservas/cierre_diario.html", {
        "fecha": fecha, "selector_fecha": selector_fecha, "total": sum(totales.values()),
        "totales": totales, "cobros": cobros,
        "jornada": jornada, "saldo_jornada": saldo_jornada, "sin_importe": sin_importe,
        "cotejo": cotejo, "diferencias": diferencias,
    })


@acceso_requerido(administrador=True)
@require_http_methods(["GET", "POST"])
def cambiar_reserva(request, pk, accion):
    titulos = {
        CambioReserva.Accion.REPROGRAMAR: "Reprogramar reserva",
        CambioReserva.Accion.CANCELAR: "Cancelar reserva",
        CambioReserva.Accion.NO_ASISTIO: "Marcar inasistencia",
    }
    if accion not in titulos:
        raise Http404
    reserva = get_object_or_404(Reserva.objects.select_related("cancha"), pk=pk)
    clase_form = ReprogramacionForm if accion == CambioReserva.Accion.REPROGRAMAR else CambioReservaForm
    form = clase_form(
        request.POST if request.method == "POST" else None,
        initial={"revision": reserva.revision, "fecha": reserva.fecha, "inicio": reserva.inicio},
    )
    if request.method == "POST" and form.is_valid():
        try:
            guardar_cambio(pk, accion, form.cleaned_data, request.user)
        except ReservaInvalida as error:
            form.add_error(None, str(error))
        except IntegrityError as error:
            if getattr(getattr(error.__cause__, "diag", None), "constraint_name", None) != "reserva_sin_solapamiento":
                raise
            form.add_error(None, "Ese horario acaba de ocuparse. Elige otro.")
        else:
            messages.success(request, "Cambio registrado en el historial de la reserva.")
            return redirect("detalle", pk=pk)
    if request.method == "GET" and reserva.estado != Reserva.Estado.CONFIRMADA:
        return redirect("detalle", pk=pk)
    return render(request, "reservas/cambiar_reserva.html", {
        "reserva": reserva, "accion": accion, "titulo": titulos[accion], "form": form,
    })
