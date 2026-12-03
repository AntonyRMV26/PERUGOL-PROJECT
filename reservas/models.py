from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.db.models import F, Func, Q, Value
from django.db.models.functions import Lower

DIAS = (
    (0, "Lunes"), (1, "Martes"), (2, "Miércoles"), (3, "Jueves"),
    (4, "Viernes"), (5, "Sábado"), (6, "Domingo"),
)


class Cancha(models.Model):
    nombre = models.CharField("nombre", max_length=60)
    activa = models.BooleanField("habilitada", default=True)
    tarifa_hora = models.DecimalField("tarifa por hora (S/)", max_digits=8, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(Lower("nombre"), name="cancha_nombre_unico"),
            models.CheckConstraint(condition=Q(tarifa_hora__isnull=True) | Q(tarifa_hora__gt=0), name="cancha_tarifa_positiva"),
        ]

    def __str__(self):
        return self.nombre


class HorarioAtencion(models.Model):
    dia = models.PositiveSmallIntegerField(choices=DIAS, unique=True)
    habilitado = models.BooleanField(default=True)
    apertura = models.TimeField(null=True, blank=True)
    cierre = models.TimeField(null=True, blank=True)

    class Meta:
        ordering = ["dia"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(habilitado=False, apertura__isnull=True, cierre__isnull=True)
                    | Q(habilitado=True, apertura__isnull=False, cierre__isnull=False, apertura__lt=F("cierre"))
                ),
                name="horario_atencion_valido",
            ),
        ]


class Reserva(models.Model):
    class Estado(models.TextChoices):
        CONFIRMADA = "confirmada", "Reservada"
        CANCELADA = "cancelada", "Cancelada"
        NO_ASISTIO = "no_asistio", "No asistió"

    class Canal(models.TextChoices):
        PRESENCIAL = "presencial", "Presencial"
        LLAMADA = "llamada", "Llamada"
        WHATSAPP = "whatsapp", "WhatsApp"

    cancha = models.ForeignKey(Cancha, on_delete=models.PROTECT, related_name="reservas")
    fecha = models.DateField()
    inicio = models.TimeField()
    fin = models.TimeField()
    cliente = models.CharField(max_length=100)
    telefono = models.CharField(max_length=25)
    tipo_uso = models.CharField(max_length=100)
    canal = models.CharField(max_length=12, choices=Canal.choices)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado_en = models.DateTimeField(auto_now_add=True)
    tarifa_hora_aplicada = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    importe = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    estado = models.CharField(
        max_length=12, choices=Estado.choices, default=Estado.CONFIRMADA, db_default=Estado.CONFIRMADA,
    )
    revision = models.PositiveIntegerField(default=0, db_default=0)

    class Meta:
        ordering = ["fecha", "inicio", "id"]
        indexes = [models.Index(fields=["fecha", "cancha", "inicio"])]
        constraints = [
            models.CheckConstraint(condition=Q(inicio__lt=F("fin")), name="reserva_horas_validas"),
            models.CheckConstraint(
                condition=Q(estado__in=["confirmada", "cancelada", "no_asistio"]),
                name="reserva_estado_valido",
            ),
            models.CheckConstraint(
                condition=Q(importe__isnull=True, tarifa_hora_aplicada__isnull=True)
                | Q(importe__isnull=False, tarifa_hora_aplicada__isnull=False, importe__gte=0, tarifa_hora_aplicada__gt=0),
                name="reserva_importe_y_tarifa_validos",
            ),
            ExclusionConstraint(
                name="reserva_sin_solapamiento",
                condition=~Q(estado="cancelada"),
                expressions=[
                    ("cancha", RangeOperators.EQUAL),
                    (
                        Func(
                            F("fecha") + F("inicio"), F("fecha") + F("fin"), Value("[)"),
                            function="TSRANGE", output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
            ),
        ]


class CambioReserva(models.Model):
    class Accion(models.TextChoices):
        REPROGRAMAR = "reprogramar", "Reprogramación"
        CANCELAR = "cancelar", "Cancelación"
        NO_ASISTIO = "no_asistio", "Inasistencia"

    reserva = models.ForeignKey(Reserva, on_delete=models.PROTECT, related_name="cambios")
    accion = models.CharField(max_length=12, choices=Accion.choices)
    motivo = models.CharField(max_length=240)
    anterior = models.CharField(max_length=80)
    actual = models.CharField(max_length=80)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-registrado_en", "-pk"]


class Pago(models.Model):
    class Medio(models.TextChoices):
        EFECTIVO = "efectivo", "Efectivo"
        YAPE = "yape", "Yape"

    reserva = models.ForeignKey(Reserva, on_delete=models.PROTECT, related_name="pagos")
    importe = models.DecimalField(max_digits=10, decimal_places=2)
    fecha = models.DateField()
    medio = models.CharField(max_length=8, choices=Medio.choices)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    registrado_en = models.DateTimeField(auto_now_add=True)
    clave_envio = models.UUIDField(editable=False)

    class Meta:
        ordering = ["-fecha", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(importe__gt=0), name="pago_importe_positivo"),
            models.CheckConstraint(condition=Q(medio__in=["efectivo", "yape"]), name="pago_medio_valido"),
            models.UniqueConstraint(fields=["reserva", "clave_envio"], name="pago_envio_unico_por_reserva"),
        ]


class CambioConfiguracion(models.Model):
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    fecha = models.DateTimeField(auto_now_add=True)
    elemento = models.CharField(max_length=60)
    anterior = models.CharField(max_length=100, blank=True)
    actual = models.CharField(max_length=100)

    class Meta:
        ordering = ["-fecha", "-id"]
