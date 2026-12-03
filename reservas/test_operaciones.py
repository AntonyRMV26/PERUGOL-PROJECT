from datetime import time, timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .access import ADMINISTRACION, TRABAJADORES
from .models import CambioReserva, Cancha, Pago, Reserva
from .test_cobros import datos_pago
from .tests import crear_usuario, datos_reserva


class OperacionesTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario("supervisora", ADMINISTRACION)
        cls.trabajador = crear_usuario("operador", TRABAJADORES)
        cls.cancha = Cancha.objects.get(nombre="Cancha 1")
        hoy = timezone.localdate()
        cls.fecha = hoy + timedelta(days=(1 - hoy.weekday()) % 7 + 7)
        cls.reserva = cls.crear_reserva(cls.fecha, time(18))

    @classmethod
    def crear_reserva(cls, fecha, hora, cliente="Reserva de prueba"):
        return Reserva.objects.create(
            cancha=cls.cancha, fecha=fecha, inicio=hora, fin=time(hora.hour + 1),
            cliente=cliente, telefono="900000000", tipo_uso="Fulbito",
            canal=Reserva.Canal.LLAMADA, registrado_por=cls.trabajador,
            importe=Decimal("90"), tarifa_hora_aplicada=Decimal("90"),
        )

    def pago(self, reserva, fecha, importe, medio=Pago.Medio.EFECTIVO):
        return Pago.objects.create(
            reserva=reserva, fecha=fecha, importe=Decimal(importe), medio=medio,
            registrado_por=self.trabajador, clave_envio=uuid4(),
        )

    def cambiar(self, accion, *, reserva=None, **campos):
        reserva = reserva or self.reserva
        url = reverse("cambiar_reserva", args=[reserva.pk, accion])
        return self.client.post(url, {"revision": reserva.revision, "motivo": "Solicitud del cliente"} | campos)

    def test_cierre_usa_fecha_de_cobro_y_saldo_al_corte(self):
        corte = timezone.localdate() - timedelta(days=3)
        reserva = self.crear_reserva(corte, time(17))
        self.pago(reserva, corte - timedelta(days=1), "20")
        self.pago(reserva, corte, "30")
        self.pago(reserva, corte + timedelta(days=1), "10")
        self.pago(self.reserva, corte, "60", Pago.Medio.YAPE)

        self.client.force_login(self.admin)
        url = reverse("cierre_diario") + f"?fecha={corte:%Y-%m-%d}"
        respuesta = self.client.get(url)
        self.assertEqual(respuesta.context["total"], Decimal("90"))
        self.assertEqual(respuesta.context["totales"], {"efectivo": Decimal("30"), "yape": Decimal("60")})
        self.assertEqual(respuesta.context["saldo_jornada"], Decimal("40"))
        self.assertEqual(len(respuesta.context["cobros"]), 2)
        cotejo = self.client.post(url, {"efectivo": "29", "yape": "60"})
        self.assertContains(cotejo, "Faltante")
        self.assertContains(cotejo, "Coincide con el registro")
        self.assertEqual(Pago.objects.count(), 4)

    def test_cierre_vacio_y_permisos(self):
        self.client.force_login(self.trabajador)
        url = reverse("cierre_diario")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {"efectivo": "0"}).status_code, 403)
        self.assertEqual(self.cambiar("cancelar").status_code, 403)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url), "No hay cobros registrados")
        self.assertContains(self.client.post(url, {}), "Ingresa al menos un monto")

    def test_cierre_rechaza_fecha_erronea_sin_mostrar_otra_jornada(self):
        self.client.force_login(self.admin)
        url = reverse("cierre_diario")
        futuro = timezone.localdate() + timedelta(days=1)
        for consulta in ("fecha=", "fecha=2026-02-30", f"fecha={futuro:%Y-%m-%d}"):
            for metodo in (self.client.get, self.client.post):
                with self.subTest(consulta=consulta, metodo=metodo.__name__):
                    respuesta = metodo(f"{url}?{consulta}")
                    self.assertEqual(respuesta.status_code, 400)
                    self.assertTrue(respuesta.context["selector_fecha"].errors)
                    self.assertNotContains(respuesta, "Total cobrado", status_code=400)

    def test_reprogramar_conserva_importe_y_pagos_y_libera_horario_anterior(self):
        pago = self.pago(self.reserva, timezone.localdate(), "30")
        self.client.force_login(self.admin)
        fecha_nueva = self.fecha + timedelta(days=1)
        respuesta = self.cambiar("reprogramar", fecha=fecha_nueva, inicio="19:00")
        self.assertRedirects(respuesta, reverse("detalle", args=[self.reserva.pk]))
        self.reserva.refresh_from_db()
        self.assertEqual((self.reserva.fecha, self.reserva.inicio, self.reserva.fin), (fecha_nueva, time(19), time(20)))
        self.assertEqual(self.reserva.importe, Decimal("90"))
        self.assertEqual(self.reserva.pagos.get().pk, pago.pk)
        cambio = self.reserva.cambios.get()
        self.assertEqual(cambio.usuario, self.admin)
        self.assertIn(self.fecha.strftime("%d/%m/%Y"), cambio.anterior)
        self.assertIn(fecha_nueva.strftime("%d/%m/%Y"), cambio.actual)
        libre = self.client.get(reverse("disponibilidad"), datos_reserva(self.cancha, fecha=self.fecha))
        self.assertTrue(libre.json()["disponible"])

    def test_rechaza_cruces_y_cambios_desde_formularios_desactualizados(self):
        self.crear_reserva(self.fecha, time(20), "Reserva ocupada")
        self.client.force_login(self.admin)
        respuesta = self.cambiar("reprogramar", fecha=self.fecha, inicio="19:30")
        self.assertContains(respuesta, "La cancha ya está ocupada")
        self.assertFalse(CambioReserva.objects.exists())

        self.assertEqual(self.cambiar("reprogramar", fecha=self.fecha, inicio="18:30").status_code, 302)
        self.assertContains(self.cambiar("cancelar"), "La reserva cambió")
        self.assertEqual(CambioReserva.objects.count(), 1)

    def test_cancelacion_libera_horario_sin_borrar_abonos(self):
        hoy = timezone.localdate()
        self.pago(self.reserva, hoy, "30")
        self.client.force_login(self.admin)
        self.assertEqual(self.cambiar("cancelar").status_code, 302)
        self.reserva.refresh_from_db()
        self.assertEqual(self.reserva.estado, Reserva.Estado.CANCELADA)
        self.assertEqual(self.reserva.pagos.count(), 1)
        self.assertContains(self.client.get(reverse("pagos"), {"estado": "revision"}), self.reserva.cliente)
        self.assertNotContains(self.client.get(reverse("pagos")), self.reserva.cliente)
        self.assertContains(self.client.post(reverse("nuevo_pago", args=[self.reserva.pk]), datos_pago("10")),
                            "Esta reserva ya no admite pagos")
        self.assertContains(self.client.get(reverse("cierre_diario")), "S/ 30")
        nueva = self.client.post(reverse("nueva_reserva"), datos_reserva(self.cancha, fecha=self.fecha))
        self.assertEqual(nueva.status_code, 302)
        self.assertEqual(Reserva.objects.filter(fecha=self.fecha, inicio=time(18)).count(), 2)

    def test_inasistencia_solo_despues_del_fin_y_conserva_evidencia_en_agenda(self):
        self.client.force_login(self.admin)
        self.assertContains(self.cambiar("no_asistio"), "cuando termine el horario")
        pasada = self.crear_reserva(self.fecha - timedelta(days=21), time(18))
        self.assertEqual(self.cambiar("no_asistio", reserva=pasada).status_code, 302)
        pasada.refresh_from_db()
        self.assertEqual(pasada.estado, Reserva.Estado.NO_ASISTIO)
        self.assertContains(self.client.get(reverse("agenda"), {"fecha": pasada.fecha}), "No asistió")
        self.assertEqual(pasada.cambios.get().accion, CambioReserva.Accion.NO_ASISTIO)
