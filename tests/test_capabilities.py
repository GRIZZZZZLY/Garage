"""Синтетические доказательства применимости. В поставку не входят."""

from unittest import TestCase
from garage.capabilities import Description, DESCRIPTIONS, resolve, parameter
from garage.results import Field


class Rules(TestCase):
    def test_exact_partial_ambiguous(self):
        vin = b"TESTCAR0000000123"
        positions = ((0, 84), (7, 48), (10, 48))
        base = (("Марка", "Пример"),)
        first = Description("A", positions, base + (("Модель", "Первая"),))
        second = Description("Б", positions, base + (("Модель", "Вторая"),))
        partial = Description("В", positions, base)
        self.assertEqual(DESCRIPTIONS, ())
        self.assertEqual(resolve(vin), ())
        self.assertEqual(resolve(vin, [first])[1]["value"], "Первая")
        self.assertEqual(len(resolve(vin, [partial])), 1)
        self.assertIsNone(resolve(vin, [first, partial])[1]["value"])
        brand, model = resolve(vin, [first, second])
        self.assertEqual(brand["value"], "Пример")
        self.assertIsNone(model["value"])
        self.assertEqual(model["status"], "Конфликт данных")
        self.assertEqual(len(model["evidence"]), 2)
        self.assertEqual(resolve(vin, [Description("X", positions[:1], base)]), ())

    def test_contradiction_and_zero(self):
        f = Field("ok", 0, "км/ч")
        row = parameter("7E9", 13, False, f, "Карта")
        self.assertEqual(row.state, "Конфликт данных")
        self.assertIn("не заявлено", row.evidence)
        self.assertEqual(row.value, "0 км/ч")
        self.assertEqual(parameter("7E9", 13, True, f, "Карта").state, "Прочитано")
