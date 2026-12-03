import re
from decimal import Decimal
from uuid import uuid4

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone

from .access import tiene_acceso
from .models import Cancha, HorarioAtencion, Pago, Reserva


class AccesoForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not tiene_acceso(user):
            raise ValidationError("Tu cuenta aún no tiene acceso al sistema.", code="sin_rol")


class FechaInput(forms.DateInput):
    input_type = "date"

    def __init__(self):
        super().__init__(format="%Y-%m-%d")


class HoraInput(forms.TimeInput):
    input_type = "time"

    def __init__(self):
        super().__init__(format="%H:%M", attrs={"step": 60})


def validar_minutos(valor):
    if valor.second or valor.microsecond:
        raise ValidationError("Ingresa la hora con precisión de minutos.")


class IntervaloForm(forms.Form):
    cancha = forms.ModelChoiceField(
        queryset=Cancha.objects.filter(activa=True), empty_label="Selecciona una cancha",
    )
    fecha = forms.DateField(widget=FechaInput(), input_formats=["%Y-%m-%d"])
    inicio = forms.TimeField(label="Hora de inicio", widget=HoraInput(), validators=[validar_minutos])
    fin = forms.TimeField(label="Hora de fin", widget=HoraInput(), validators=[validar_minutos])

    def clean(self):
        datos = super().clean()
        inicio, fin = datos.get("inicio"), datos.get("fin")
        if inicio is not None and fin is not None and inicio >= fin:
            self.add_error("fin", "La hora de fin debe ser posterior a la de inicio.")
        return datos


class ReservaForm(IntervaloForm):
    cliente = forms.CharField(label="Nombre del cliente", max_length=100)
    telefono = forms.CharField(
        label="Teléfono", max_length=25,
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    canal = forms.ChoiceField(
        label="Canal de solicitud", choices=[("", "Selecciona un canal"), *Reserva.Canal.choices],
    )
    tipo_uso = forms.CharField(
        label="Tipo de uso", max_length=100,
        widget=forms.TextInput(attrs={"placeholder": "Ej. partido de fulbito"}),
    )

    def clean_telefono(self):
        valor = self.cleaned_data["telefono"]
        if not re.fullmatch(r"\+?[\d ()-]+", valor) or not 7 <= sum(c.isdecimal() for c in valor) <= 15:
            raise ValidationError("Ingresa un teléfono válido de 7 a 15 dígitos.")
        return valor


class CanchaForm(forms.ModelForm):
    class Meta:
        model = Cancha
        fields = ["nombre", "activa"]


class TarifaForm(forms.Form):
    tarifa_hora = forms.DecimalField(
        label="Tarifa por hora (S/)", required=False, max_digits=8,
        decimal_places=2, min_value=Decimal("0.01"),
    )


class PagoForm(forms.Form):
    importe = forms.DecimalField(
        label="Importe del abono (S/)", max_digits=10,
        decimal_places=2, min_value=Decimal("0.01"),
    )
    fecha = forms.DateField(label="Fecha del cobro", widget=FechaInput(), input_formats=["%Y-%m-%d"])
    medio = forms.ChoiceField(
        label="Medio de pago", choices=[("", "Selecciona un medio"), *Pago.Medio.choices],
    )
    clave_envio = forms.UUIDField(widget=forms.HiddenInput, initial=uuid4)

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha > timezone.localdate():
            raise ValidationError("La fecha del cobro no puede estar en el futuro.")
        return fecha


class CambioReservaForm(forms.Form):
    motivo = forms.CharField(
        label="Motivo", max_length=240, widget=forms.Textarea(attrs={"rows": 3}),
    )
    revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)


class ReprogramacionForm(CambioReservaForm):
    fecha = forms.DateField(label="Nueva fecha", widget=FechaInput(), input_formats=["%Y-%m-%d"])
    inicio = forms.TimeField(label="Nueva hora de inicio", widget=HoraInput(), validators=[validar_minutos])


class FechaCierreForm(forms.Form):
    fecha = forms.DateField(label="Fecha del cierre", widget=FechaInput(), input_formats=["%Y-%m-%d"])

    def clean_fecha(self):
        fecha = self.cleaned_data["fecha"]
        if fecha > timezone.localdate():
            raise ValidationError("Elige el día de hoy o una fecha anterior.")
        return fecha


class CotejoForm(forms.Form):
    efectivo = forms.DecimalField(
        label="Efectivo contado (S/)", required=False, min_value=Decimal("0"),
        max_digits=14, decimal_places=2,
    )
    yape = forms.DecimalField(
        label="Yape verificado (S/)", required=False, min_value=Decimal("0"),
        max_digits=14, decimal_places=2,
    )


class HorarioForm(forms.ModelForm):
    apertura = forms.TimeField(required=False, widget=HoraInput(), validators=[validar_minutos])
    cierre = forms.TimeField(required=False, widget=HoraInput(), validators=[validar_minutos])

    class Meta:
        model = HorarioAtencion
        fields = ["habilitado", "apertura", "cierre"]

    def clean(self):
        datos = super().clean()
        if not datos.get("habilitado"):
            datos.update(apertura=None, cierre=None)
            return datos
        apertura, cierre = datos.get("apertura"), datos.get("cierre")
        if apertura is None and not self.has_error("apertura"):
            self.add_error("apertura", "Indica la hora de apertura.")
        if cierre is None and not self.has_error("cierre"):
            self.add_error("cierre", "Indica la hora de cierre.")
        if apertura is not None and cierre is not None and apertura >= cierre:
            self.add_error("cierre", "El cierre debe ser posterior a la apertura.")
        return datos
