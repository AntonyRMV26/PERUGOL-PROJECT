from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.db.models import Q, Sum

from .models import Pago, Reserva

CENTAVO = Decimal("0.01")
CERO = Decimal("0.00")


class CobroInvalido(Exception):
    pass


def calcular_importe(tarifa, inicio, fin):
    if tarifa is None:
        return None
    duracion = (fin.hour - inicio.hour) * 60 + fin.minute - inicio.minute
    return (tarifa * duracion / 60).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def con_importes(reservas, *, hasta=None):
    filtro = Q(pagos__fecha__lte=hasta) if hasta is not None else None
    return reservas.annotate(abonos=Sum("pagos__importe", filter=filtro, default=CERO))


def resumen_cobro(importe, abonado):
    if importe is None:
        return {"importe": None, "abonado": abonado, "saldo": None, "estado": "Por definir"}

    saldo = importe - abonado
    estado = "Pagado" if saldo == CERO else "Parcial" if abonado > CERO else "Pendiente"
    return {"importe": importe, "abonado": abonado, "saldo": saldo, "estado": estado}


def resumen_reserva(reserva):
    if reserva.estado != Reserva.Estado.CONFIRMADA:
        estado = "En revisión" if reserva.abonos > CERO else reserva.get_estado_display()
        return {"importe": reserva.importe, "abonado": reserva.abonos, "saldo": None, "estado": estado}
    return resumen_cobro(reserva.importe, reserva.abonos)


@transaction.atomic
def registrar_pago(reserva_id, datos, usuario):
    # Cada cobro bloquea la reserva hasta validar el saldo y guardar el abono.
    reserva = Reserva.objects.select_for_update().get(pk=reserva_id)
    anterior = reserva.pagos.filter(clave_envio=datos["clave_envio"]).first()
    if anterior:
        mismos_datos = all(getattr(anterior, campo) == datos[campo] for campo in ("importe", "fecha", "medio"))
        if anterior.registrado_por_id != usuario.pk or not mismos_datos:
            raise CobroInvalido("Este formulario ya se usó. Abre de nuevo el registro de pagos.")
        return False

    if reserva.estado != Reserva.Estado.CONFIRMADA:
        raise CobroInvalido("Esta reserva ya no admite pagos.")
    if reserva.importe is None:
        raise CobroInvalido("Administración debe fijar el importe de la reserva antes de registrar un pago.")
    if datos["importe"] <= CERO:
        raise CobroInvalido("El importe debe ser mayor que cero.")

    abonado = reserva.pagos.aggregate(total=Sum("importe", default=CERO))["total"]
    if datos["importe"] > reserva.importe - abonado:
        raise CobroInvalido("El importe supera el saldo pendiente de la reserva.")

    Pago.objects.create(reserva=reserva, registrado_por=usuario, **datos)
    return True
