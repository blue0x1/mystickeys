"""MS-1603 (1462:1603, Vector 16 HX AI): 4-byte zone-select mask.

Regression tests for "whole keyboard only changes the upper half" and
"zones 1-4 light nothing": the controller needs ``02 01 M0 M1 M2 M3``.
Byte layout verified on a Vector 16 HX AI A2XWHG (bcdDevice 5.00).
"""

import unittest
from unittest import mock

from helpers import (MYSTICLIGHT_DESCRIPTOR, fake_ms1603, fake_mysticlight,
                     keyframes_of)

from mystickeys import backends, device, live, report
from mystickeys.backends import (KeyboardError, MysticLightBackend,
                                 MysticLightWideBackend)
from mystickeys.hidraw import parse_descriptor

ALL4 = bytes([2, 1, 0xFF, 0xFF, 0xFF, 0xFF])


def selects(kb):
    return [p for p in kb.dev.sent if p[1] == 1]


class Detection(unittest.TestCase):
    def detect(self, devices, descriptors=None):
        descriptors = descriptors or {}
        with mock.patch.object(backends, "enumerate_devices", return_value=devices), \
             mock.patch.object(backends, "read_descriptor",
                               side_effect=lambda n: descriptors.get(n)), \
             mock.patch.object(backends, "device_name", return_value=""):
            return backends.detect_info()

    def test_1603_gets_wide_backend(self):
        hit = self.detect([("/dev/hidraw1", 0x1462, 0x1603)])
        self.assertIs(hit[0], MysticLightWideBackend)
        self.assertEqual(hit[4], "known USB ID")

    def test_other_models_keep_one_byte_backend(self):
        for pid in (0x1601, 0x1605, 0x1562, 0x1563, 0x1564, 0x1570, 0x1572):
            hit = self.detect([("/dev/hidraw1", 0x1462, pid)])
            self.assertIs(hit[0], MysticLightBackend, hex(pid))

    def test_unlisted_laptop_never_gets_wide_mask(self):
        # same descriptor as the 1603: the wide mask needs the exact USB ID
        desc = parse_descriptor(MYSTICLIGHT_DESCRIPTOR)
        hit = self.detect([("/dev/hidraw5", 0x1462, 0x1599)], {"/dev/hidraw5": desc})
        self.assertIs(hit[0], MysticLightBackend)

    def test_1603_listed_once(self):
        self.assertNotIn((0x1462, 0x1603), MysticLightBackend.ids)
        self.assertIn((0x1462, 0x1603), MysticLightWideBackend.ids)


class WholeKeyboard(unittest.TestCase):
    def test_color_selects_all_four_mask_bytes(self):
        kb = fake_ms1603()
        kb.set_color((255, 0, 0), save=False)
        select, effect = kb.dev.sent
        self.assertEqual(select[:6], ALL4)
        self.assertEqual(select[6:], bytes(58))
        self.assertEqual(effect[:3], bytes([2, 2, 1]))  # steady
        self.assertEqual(keyframes_of(effect), [(0, (255, 0, 0)), (100, (255, 0, 0))])

    def test_off_selects_all_four_mask_bytes(self):
        kb = fake_ms1603()
        kb.turn_off(save=False)
        select, effect = kb.dev.sent
        self.assertEqual(select[:6], ALL4)
        self.assertEqual(effect[2], 0)  # mode 0 = really off

    def test_effects_use_wide_mask(self):
        for call in (lambda kb: kb.set_breath([(0, 255, 0)], save=False),
                     lambda kb: kb.set_cycle([(1, 2, 3), (4, 5, 6)], save=False),
                     lambda kb: kb.set_wave([(1, 2, 3), (4, 5, 6)], save=False)):
            kb = fake_ms1603()
            call(kb)
            self.assertEqual(selects(kb)[0][:6], ALL4)

    def test_save_and_restore_unchanged(self):
        kb = fake_ms1603()
        kb.set_color((1, 2, 3), save=True)
        self.assertEqual(kb.dev.sent[-1][:2], bytes([2, 0xA0]))
        kb.restore()
        self.assertEqual(kb.dev.sent[-1][:2], bytes([2, 0xB0]))


class Zones(unittest.TestCase):
    def test_each_zone_is_one_mask_byte(self):
        expected = {"1": [0xFF, 0, 0, 0], "2": [0, 0xFF, 0, 0], "3": [0, 0, 0xFF, 0]}
        for zone, mask in expected.items():
            kb = fake_ms1603()
            kb.set_color((255, 255, 255), zone=zone, save=False)
            self.assertEqual(list(selects(kb)[0][2:6]), mask, zone)
            self.assertEqual(selects(kb)[0][6:], bytes(58))

    def test_zones_cover_whole_keyboard(self):
        z = MysticLightWideBackend.zones
        self.assertEqual(z["1"] | z["2"] | z["3"], 0x00FFFFFF)
        self.assertEqual(z["all"] & 0x00FFFFFF, 0x00FFFFFF)

    def test_zone_4_rejected(self):
        # mask byte 3 lights nothing on the verified unit
        with self.assertRaises(KeyboardError):
            fake_ms1603().set_color((1, 1, 1), zone="4")

    def test_zone_colors(self):
        kb = fake_ms1603()
        kb.set_zone_colors({"1": (255, 0, 0), "2": (0, 255, 0), "3": (0, 0, 255)},
                           save=False)
        self.assertEqual([list(p[2:6]) for p in selects(kb)],
                         [[0xFF, 0, 0, 0], [0, 0xFF, 0, 0], [0, 0, 0xFF, 0]])

    def test_every_zone_has_a_label(self):
        names = [z for z in MysticLightWideBackend.zones if z != "all"]
        self.assertEqual(sorted(MysticLightWideBackend.zone_labels), names)

    def test_live_effects_see_three_zones(self):
        self.assertEqual(live.physical_zones(fake_ms1603()), ["1", "2", "3"])

    def test_mask_wider_than_controller_rejected(self):
        with self.assertRaises(KeyboardError):
            fake_ms1603()._select(1 << 32)
        with self.assertRaises(KeyboardError):
            fake_mysticlight()._select(0x100)


class OneByteModelsUnchanged(unittest.TestCase):
    """Compatibility: the 1601 & co. must still get exactly one mask byte."""

    def test_whole_keyboard_select(self):
        kb = fake_mysticlight()
        kb.set_color((255, 0, 0), save=False)
        self.assertEqual(kb.dev.sent[0][:3], bytes([2, 1, 0xFF]))
        self.assertEqual(kb.dev.sent[0][3:], bytes(61))

    def test_four_zones(self):
        for zone, mask in (("1", 1), ("2", 2), ("3", 4), ("4", 8)):
            kb = fake_mysticlight()
            kb.set_color((1, 1, 1), zone=zone, save=False)
            self.assertEqual(kb.dev.sent[0][2:], bytes([mask]) + bytes(61))

    def test_no_zone_labels(self):
        self.assertEqual(MysticLightBackend.zone_labels, {})


class CompatAPI(unittest.TestCase):
    def test_msikeyboard_picks_wide_backend_by_pid(self):
        kb = device.MSIKeyboard("/dev/null", pid=0x1603)
        self.assertIsInstance(kb._be, MysticLightWideBackend)
        kb = device.MSIKeyboard("/dev/null", pid=0x1601)
        self.assertNotIsInstance(kb._be, MysticLightWideBackend)

    def test_msikeyboard_explicit_path_uses_real_usb_id(self):
        with mock.patch.object(device, "enumerate_devices",
                               return_value=[("/dev/hidraw1", 0x1462, 0x1603)]):
            kb = device.MSIKeyboard("/dev/hidraw1")
        self.assertIsInstance(kb._be, MysticLightWideBackend)

    def test_product_ids_still_include_1603(self):
        self.assertIn(0x1603, device.PRODUCT_IDS)
        self.assertIn(0x1601, device.PRODUCT_IDS)


class Report(unittest.TestCase):
    def scripted(self, *answers):
        it = iter(answers)
        return lambda prompt: next(it)

    def test_zone_questions_name_the_key_group(self):
        kb = fake_ms1603()
        prompts = []
        answers = iter(["r", "g", "b", "y", "y", "y", "y", "y", "l"])

        def ask(prompt):
            prompts.append(prompt)
            return next(answers)
        results = dict(report.run_tests(kb, ask))
        self.assertEqual(set(results.values()), {"ok"})
        self.assertEqual([k for k in results if k.startswith("Zone")],
                         ["Zone 1 alone", "Zone 2 alone", "Zone 3 alone"])
        self.assertIn("top-left block", prompts[4])
        self.assertEqual(kb.dev.packets(0xA0), [])  # never saved

    def test_zone_problems(self):
        kb = fake_ms1603()
        results = dict(report.run_tests(
            kb, self.scripted("r", "g", "b", "y", "n", "p", "a", "y", "l")))
        self.assertEqual(results["Zone 1 alone"], "nothing lit")
        self.assertEqual(results["Zone 2 alone"], "different keys lit")
        self.assertEqual(results["Zone 3 alone"], "whole keyboard lit")

    def test_zone_test_blanks_whole_keyboard_first(self):
        kb = fake_ms1603()
        report.run_tests(kb, self.scripted("r", "g", "b", "y", "y", "y", "y",
                                           "y", "l"))
        # before each zone: select all 4 bytes + mode 0, then that zone's byte
        sent = kb.dev.sent
        zone_selects = [i for i, p in enumerate(sent)
                        if p[1] == 1 and list(p[2:6]) == [0xFF, 0, 0, 0]]
        i = zone_selects[0]
        self.assertEqual(sent[i - 2][:6], ALL4)
        self.assertEqual(sent[i - 1][:3], bytes([2, 2, 0]))


class Typing(unittest.TestCase):
    Z = staticmethod(live.ms1603_zone_of)

    def test_key_groups(self):
        KEY = {"esc": 1, "q": 16, "1": 2, "a": 30, "f": 33, "h": 35, "enter": 28,
               "z": 44, "space": 57, "left": 105, "numlock": 69, "kp1": 79}
        self.assertEqual(self.Z(KEY["esc"]), 0)
        self.assertEqual(self.Z(KEY["1"]), 0)
        self.assertEqual(self.Z(KEY["q"]), 0)
        self.assertEqual(self.Z(KEY["a"]), 1)
        self.assertEqual(self.Z(KEY["f"]), 1)
        self.assertEqual(self.Z(KEY["h"]), 2)
        self.assertEqual(self.Z(KEY["enter"]), 2)
        self.assertEqual(self.Z(KEY["z"]), 2)
        self.assertEqual(self.Z(KEY["space"]), 2)
        self.assertEqual(self.Z(KEY["left"]), 2)
        self.assertEqual(self.Z(KEY["numlock"]), 1)
        self.assertEqual(self.Z(KEY["kp1"]), 2)
        self.assertIsNone(self.Z(9999))

    def test_make_effect_uses_layout(self):
        eff = live.make_effect("typing", fake_ms1603())
        self.assertEqual(eff.n, 3)
        self.assertEqual(eff._zone_of(30), 1)  # 'a'
        eff = live.make_effect("typing", fake_mysticlight())
        self.assertEqual(eff.n, 4)
        self.assertEqual(eff._zone_of(79), 3)  # numpad -> rightmost zone

    def test_make_effect_other_effects(self):
        self.assertEqual(live.make_effect("fire", fake_ms1603()).n, 3)


if __name__ == "__main__":
    unittest.main()
