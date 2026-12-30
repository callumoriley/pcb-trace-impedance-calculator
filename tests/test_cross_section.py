import unittest
from io import BytesIO

from PIL import Image, ImageColor

from cross_section import COLORS, TYPES, build_section, defaults

RGB = {key: ImageColor.getrgb(color) for key, color in COLORS.items()}


def box(section, material):
    return next(region.box for region in section.regions if region.material == material)


class CrossSectionTests(unittest.TestCase):
    def test_bmp_format_and_exact_palette_for_every_layout(self):
        for kind in TYPES:
            with self.subTest(kind=kind):
                section = build_section(kind, defaults(kind))
                stream = BytesIO()
                section.save_bmp(stream)
                header = stream.getvalue()
                self.assertEqual(header[:2], b"BM")
                self.assertEqual(int.from_bytes(header[28:30], "little"), 24)
                self.assertEqual(int.from_bytes(header[30:34], "little"), 0)
                expected = {"ground", "signal", "substrate"}
                if "differential" in kind:
                    expected.add("negative")
                if kind != "stripline":
                    expected.add("air")
                if kind in ("microstrip", "differential_pair"):
                    expected.add("mask")
                with Image.open(stream) as image:
                    self.assertEqual(image.mode, "RGB")
                    self.assertEqual(image.size, (section.width, section.height))
                    self.assertEqual({c for _, c in image.getcolors()}, {RGB[k] for k in expected})
                    self.assertEqual(image.tobytes(), section.image().tobytes())

    def test_mask_covers_trace_and_can_be_omitted(self):
        dims = defaults("microstrip")
        section = build_section("microstrip", dims)
        image = section.image()
        x, y, right, bottom = box(section, "signal")
        self.assertEqual(section.layer_pixels["Copper"], bottom - y)
        self.assertEqual(
            section.layer_pixels["Mask"],
            y - 1 - round(3 * dims["substrate_h"] * section.pixels_per_mm),
        )
        for point in [(x, y - 1), (x - 1, y), (right, y), (0, bottom - 1)]:
            self.assertEqual(image.getpixel(point), RGB["mask"])
        self.assertEqual(image.getpixel((x, bottom)), RGB["substrate"])
        self.assertEqual(image.getpixel((x, 1)), RGB["air"])
        dims.update(mask_thickness=0, mask_er="")
        bare = build_section("microstrip", dims)
        self.assertIsNone(bare.mask_er)
        self.assertNotIn("Mask", bare.layer_pixels)
        self.assertNotIn(RGB["mask"], {c for _, c in bare.image().getcolors()})

    def test_stripline_has_continuous_dielectric_on_both_sides(self):
        dims = defaults("stripline")
        dims.update(top_dielectric=0.25, thickness=0.07)
        section = build_section("stripline", dims)
        image = section.image()
        x, y, right, bottom = box(section, "signal")
        self.assertEqual(image.getpixel((x - 1, y)), RGB["substrate"])
        self.assertEqual(image.getpixel((right, y)), RGB["substrate"])
        copper = bottom - y
        self.assertAlmostEqual(y - copper, 0.25 * section.pixels_per_mm, delta=0.5)
        self.assertAlmostEqual(
            section.height - copper - bottom, 1.35 * section.pixels_per_mm, delta=0.5
        )
        self.assertEqual(image.getpixel((x, 0)), RGB["ground"])
        self.assertEqual(image.getpixel((x, section.height - 1)), RGB["ground"])

    def test_differential_and_coplanar_gaps_are_edge_to_edge(self):
        dims = defaults("coplanar_differential")
        section = build_section("coplanar_differential", dims)
        x, y, right, _ = box(section, "signal")
        x2, _, right2, _ = box(section, "negative")
        self.assertEqual(right - x, right2 - x2)
        self.assertEqual(x, section.width - right2)
        self.assertAlmostEqual(x2 - right, dims["spacing"] * section.pixels_per_mm, delta=0.5)
        grounds = [r.box for r in section.regions if r.material == "ground" and r.box[1] == y]
        self.assertEqual(len(grounds), 2)
        self.assertEqual(x - grounds[0][2], grounds[1][0] - right2)
        self.assertAlmostEqual(
            x - grounds[0][2], dims["ground_gap"] * section.pixels_per_mm, delta=0.5
        )

    def test_fine_grid_and_too_small_features(self):
        dims = defaults("microstrip")
        standard = build_section("microstrip", dims)
        fine = build_section("microstrip", dims, fine=True)
        self.assertEqual(fine.pixels_per_mm, 2 * standard.pixels_per_mm)
        dims["mask_thickness"] = 0.01
        with self.assertRaisesRegex(ValueError, "fine grid"):
            build_section("microstrip", dims)
        self.assertIsNotNone(build_section("microstrip", dims, fine=True).mask_er)

    def test_invalid_dimensions_are_rejected_before_allocating_an_image(self):
        cases = [
            ("microstrip", {"width": value})
            for value in ("", None, "nan", "inf", "-inf", 0, -1, "1e305", "x")
        ]
        cases += [
            ("stripline", {"top_dielectric": 1.6}),
            ("stripline", {"top_dielectric": 1.8}),
            ("microstrip", {"mask_thickness": -1}),
            ("microstrip", {"mask_er": 0.5}),
            ("microstrip", {"dielectric_er": 0.5}),
            ("coplanar_waveguide", {"ground_gap": 1e-12}),
            ("differential_pair", {"spacing": 0}),
        ]
        for kind, changes in cases:
            with self.subTest(kind=kind, changes=changes), self.assertRaises(ValueError):
                build_section(kind, defaults(kind) | changes)
