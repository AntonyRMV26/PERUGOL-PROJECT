from concurrent.futures import ThreadPoolExecutor
from datetime import time, timedelta
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .access import ADMINISTRACION, TRABAJADORES
from .models import CambioConfiguracion, Cancha, Pago, Reserva
from .tests import MARTES, crear_usuario, datos_reserva


def crear_reserva(usuario, cancha, *, tarifa=None, total=None):
    return Reserva.objects.create(
        cancha=cancha, fecha=MARTES, inicio=time(18), fin=time(19, 30),
        cliente="Cliente de cobros", telefono="900000000", tipo_uso="Fulbito",
        canal=Reserva.Canal.LLAMADA, registrado_por=usuario,
        tarifa_hora_aplicada=tarifa, importe=total,
    )


def datos_pago(importe, medio=Pago.Medio.EFECTIVO):
    return {"importe": importe, "medio": medio, "fecha": timezone.localdate().isoformat(), "clave_envio": uuid4()}


class CobrosTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = crear_usuario("admin_cobros", ADMINISTRACION)
        cls.trabajador = crear_usuario("caja", TRABAJADORES)
        cls.cancha = Cancha.objects.get(nombre="Cancha 1")

    def test_tarifa_y_autoria_previsualizan_y_conservan_importe_historico(self):
        url_tarifa = reverse("guardar_tarifa", args=[self.cancha.pk])
        campo = f"cancha-{self.cancha.pk}-tarifa_hora"
        self.client.force_login(self.trabajador)
        self.assertEqual(self.client.get(reverse("tarifas")).status_code, 403)
        self.assertEqual(self.client.post(url_tarifa, {campo: "60"}).status_code, 403)
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.post(url_tarifa, {campo: "60"}), reverse("tarifas"))
        self.assertEqual(CambioConfiguracion.objects.get().usuario, self.admin)
        self.client.force_login(self.trabajador)
        datos = datos_reserva(self.cancha, fin="19:30")
        self.assertEqual(self.client.get(reverse("disponibilidad"), datos).json()["importe"], "90.00")
        respuesta = self.client.post(reverse("nueva_reserva"), datos)
        reserva = Reserva.objects.get()
        self.assertEqual(reserva.importe, Decimal("90.00"))
        self.assertEqual(reserva.tarifa_hora_aplicada, Decimal("60.00"))
        self.assertContains(self.client.get(respuesta.url), "Pagos de la reserva")

        self.client.force_login(self.admin)
        self.client.post(url_tarifa, {campo: "80"})
        reserva.refresh_from_db()
        self.assertEqual(reserva.importe, Decimal("90.00"))
        self.assertEqual(reserva.tarifa_hora_aplicada, Decimal("60.00"))

    def test_reserva_sin_importe_requiere_accion_expresa_de_administracion(self):
        self.client.force_login(self.trabajador)
        self.assertEqual(self.client.post(reverse("nueva_reserva"), datos_reserva(self.cancha, fin="19:30")).status_code, 302)
        reserva = Reserva.objects.get()
        self.assertIsNone(reserva.importe)
        url_fijar = reverse("fijar_importe", args=[reserva.pk])
        url_pago = reverse("nuevo_pago", args=[reserva.pk])
        self.assertEqual(self.client.post(url_fijar).status_code, 403)
        self.assertContains(self.client.post(url_pago, datos_pago("15")), "Administración debe fijar")
        self.assertFalse(Pago.objects.exists())
        self.client.force_login(self.admin)
        self.cancha.tarifa_hora = Decimal("61.00")
        self.cancha.save(update_fields=["tarifa_hora"])
        self.assertEqual(self.client.post(url_fijar).status_code, 302)
        self.assertEqual(self.client.post(url_fijar).status_code, 302)
        reserva.refresh_from_db()
        self.assertEqual(reserva.importe, Decimal("91.50"))
        self.assertEqual(CambioConfiguracion.objects.filter(usuario=self.admin).count(), 1)

    def test_abonos_mixtos_excedente_reenvio_y_filtros(self):
        reserva = crear_reserva(self.trabajador, self.cancha, tarifa=Decimal("60"), total=Decimal("90"))
        url_pago = reverse("nuevo_pago", args=[reserva.pk])
        url_detalle = reverse("detalle", args=[reserva.pk])
        self.client.force_login(self.trabajador)
        datos = datos_pago("30")
        primera = self.client.post(url_pago, datos)
        self.assertRedirects(primera, url_detalle)
        self.assertEqual(self.client.post(url_pago, datos).status_code, 302)
        self.assertEqual(Pago.objects.count(), 1)
        self.assertEqual(Pago.objects.get().registrado_por, self.trabajador)
        self.assertContains(self.client.post(url_pago, datos | {"importe": "31"}), "Este formulario ya se usó")
        self.assertContains(self.client.post(url_pago, datos_pago("60.01")), "supera el saldo")
        self.assertContains(self.client.get(reverse("pagos")), "Parcial")
        ultimo = datos_pago("60", Pago.Medio.YAPE)
        self.assertRedirects(self.client.post(url_pago, ultimo), url_detalle)
        self.assertRedirects(self.client.post(url_pago, ultimo), url_detalle)
        self.assertEqual(Pago.objects.count(), 2)
        detalle = self.client.get(url_detalle)
        self.assertContains(detalle, "Pagado")
        self.assertContains(detalle, "Yape")
        self.assertContains(detalle, "Efectivo")
        self.assertNotContains(self.client.get(reverse("pagos")), reserva.cliente)
        self.assertContains(self.client.get(reverse("pagos"), {"estado": "pagadas"}), reserva.cliente)

    def test_rechaza_importes_invalidos_y_fechas_futuras(self):
        reserva = crear_reserva(self.trabajador, self.cancha, tarifa=Decimal("60"), total=Decimal("90"))
        self.client.force_login(self.trabajador)
        url_pago = reverse("nuevo_pago", args=[reserva.pk])
        futuro = (timezone.localdate() + timedelta(days=1)).isoformat()
        for datos in (datos_pago("0"), datos_pago("-5"), datos_pago("1.123"),
                      datos_pago("5", "otro"), datos_pago("5") | {"fecha": futuro}):
            with self.subTest(datos=datos):
                respuesta = self.client.post(url_pago, datos)
                self.assertEqual(respuesta.status_code, 200)
                self.assertTrue(respuesta.context["form"].errors)
        self.assertFalse(Pago.objects.exists())


class ConcurrenciaCobrosTest(TransactionTestCase):
    def test_solo_un_abono_simultaneo_puede_cubrir_el_mismo_saldo(self):
        cancha, _ = Cancha.objects.get_or_create(nombre="Cancha 1")
        usuarios = [crear_usuario(nombre, TRABAJADORES) for nombre in ("caja_a", "caja_b")]
        reserva = crear_reserva(usuarios[0], cancha, tarifa=Decimal("60"), total=Decimal("90"))
        barrera = Barrier(2)

        def cobrar(usuario):
            try:
                cliente = Client()
                cliente.force_login(usuario)
                barrera.wait(timeout=10)
                return cliente.post(reverse("nuevo_pago", args=[reserva.pk]), datos_pago("90")).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(sorted(executor.map(cobrar, usuarios)), [200, 302])
        self.assertEqual(Pago.objects.get().importe, Decimal("90.00"))
