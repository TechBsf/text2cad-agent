"""Writes bench/tasks.jsonl: 50 CAD requests with a hand-written reference specification.

The reference ("gold") spec is what an engineer would read from the request. Parts are scored against it,
never against the intent the agent extracted itself, so a misread request cannot pass.

Tiers
  basic         single feature, plain wording
  standard      several features, cm units, blind holes, bolt circles, two hole sizes
  hard          wording or geometry that breaks naive parsing or naive layout (radius instead of diameter,
                inches, "by", Ø, M8, unknown number words, holes that do not fit with the default layout...)
  out_of_scope  parts the tool set cannot build (L-bracket, hex nut, counterbore): the right answer is to refuse
"""
from __future__ import annotations

import json
from pathlib import Path

IN = 25.4


def box(length, w, h, holes=(), fillet=None, chamfer=None):
    return {"base": "box", "length": length, "width": w, "height": h, "holes": [_h(*x) for x in holes],
            "fillet_radius": fillet, "chamfer": chamfer}


def cyl(d, h, holes=(), chamfer=None):
    return {"base": "cylinder", "diameter": d, "height": h, "holes": [_h(*x) for x in holes], "chamfer": chamfer}


def _h(d, n, depth=None):
    return {"diameter": d, "count": n, "through": depth is None, "depth": depth}


T = [
    # ---------------------------------------------------------------- basic
    ("b01", "basic", "fr", ["box"], "Bloc 60x40x30 mm", box(60, 40, 30)),
    ("b02", "basic", "en", ["box"], "Block 100 x 50 x 25 mm", box(100, 50, 25)),
    ("b03", "basic", "fr", ["box"], "Plaque 200x150x5 mm", box(200, 150, 5)),
    ("b04", "basic", "en", ["cylinder"], "Disc diameter 80 mm, thickness 6 mm", cyl(80, 6)),
    ("b05", "basic", "fr", ["cylinder"], "Cylindre de diamètre 30 mm et de hauteur 60 mm", cyl(30, 60)),
    ("b06", "basic", "fr", ["holes"], "Plaque 120x80x10 mm avec 4 trous de 8 mm", box(120, 80, 10, [(8, 4)])),
    ("b07", "basic", "en", ["holes", "number_words"], "Mounting plate 150 x 100 x 12 mm with four 10 mm holes",
     box(150, 100, 12, [(10, 4)])),
    ("b08", "basic", "fr", ["holes"], "Patte 90x30x6 mm avec 2 trous de 6.5 mm", box(90, 30, 6, [(6.5, 2)])),
    ("b09", "basic", "en", ["holes"], "Plate 100x100x15 mm with a central hole of 30 mm", box(100, 100, 15, [(30, 1)])),
    ("b10", "basic", "fr", ["cylinder", "holes"], "Rondelle diamètre 24 mm, épaisseur 2 mm, trou central de 13 mm",
     cyl(24, 2, [(13, 1)])),
    ("b11", "basic", "en", ["cylinder", "holes"], "Washer, diameter 30 mm, thickness 3 mm, central hole of 17 mm",
     cyl(30, 3, [(17, 1)])),
    ("b12", "basic", "fr", ["chamfer"], "Bloc 80x60x20 mm avec des chanfreins de 2 mm", box(80, 60, 20, chamfer=2)),
    ("b13", "basic", "en", ["fillet"], "Plate 160 x 90 x 8 mm with 10 mm fillets", box(160, 90, 8, fillet=10)),
    ("b14", "basic", "fr", ["cylinder", "holes"],
     "Entretoise cylindrique, diamètre 20 mm, longueur 35 mm, avec un trou central de 8.5 mm", cyl(20, 35, [(8.5, 1)])),
    ("b15", "basic", "en", ["cylinder", "holes"], "Spacer, diameter 16 mm, length 25 mm, with a 6.6 mm central hole",
     cyl(16, 25, [(6.6, 1)])),
    # ------------------------------------------------------------- standard
    ("s01", "standard", "fr", ["units_cm", "holes"], "Bloc de 6 x 4 x 2 cm avec un trou central de 1 cm",
     box(60, 40, 20, [(10, 1)])),
    ("s02", "standard", "en", ["units_cm", "holes"], "Plate 25 x 15 x 1 cm with 4 holes of 0.8 cm",
     box(250, 150, 10, [(8, 4)])),
    ("s03", "standard", "fr", ["holes", "chamfer"], "Plaque 200x100x8 mm avec 6 trous de 9 mm et des chanfreins de 1 mm",
     box(200, 100, 8, [(9, 6)], chamfer=1)),
    ("s04", "standard", "fr", ["holes", "two_hole_sizes"],
     "Plaque 160x120x12 mm avec un trou central de 40 mm et 4 trous de 8 mm", box(160, 120, 12, [(40, 1), (8, 4)])),
    ("s05", "standard", "fr", ["holes", "fillet", "chamfer"],
     "Plaque 140x90x10 mm avec 4 trous de 6 mm, congés de 8 mm et chanfreins de 0.5 mm",
     box(140, 90, 10, [(6, 4)], fillet=8, chamfer=0.5)),
    ("s06", "standard", "fr", ["blind_holes"], "Bloc 80x50x40 mm avec 2 trous borgnes de 10 mm, profondeur 20 mm",
     box(80, 50, 40, [(10, 2, 20)])),
    ("s07", "standard", "en", ["blind_holes"], "Block 120 x 60 x 50 mm with 4 blind holes of 8 mm, depth 15 mm",
     box(120, 60, 50, [(8, 4, 15)])),
    ("s08", "standard", "fr", ["cylinder", "bolt_circle", "two_hole_sizes"],
     "Bride cylindrique de diamètre 120 mm, épaisseur 15 mm, avec un alésage central de 50 mm et 6 trous de 10 mm",
     cyl(120, 15, [(50, 1), (10, 6)])),
    ("s09", "standard", "en", ["cylinder", "bolt_circle", "two_hole_sizes"],
     "Flange, diameter 100 mm, thickness 12 mm, with a central hole of 30 mm and 4 holes of 8 mm",
     cyl(100, 12, [(30, 1), (8, 4)])),
    ("s10", "standard", "fr", ["cylinder", "bolt_circle", "two_hole_sizes"],
     "Bride de diamètre 200 mm, épaisseur 20 mm, alésage central de 80 mm et 8 trous de 14 mm",
     cyl(200, 20, [(80, 1), (14, 8)])),
    ("s11", "standard", "en", ["cylinder", "bolt_circle", "chamfer"],
     "Disc diameter 60 mm, thickness 10 mm, 3 holes of 5 mm and 1 mm chamfers", cyl(60, 10, [(5, 3)], chamfer=1)),
    ("s12", "standard", "fr", ["holes", "number_words"], "Plaque 240x120x10 mm avec huit trous de 8 mm",
     box(240, 120, 10, [(8, 8)])),
    ("s13", "standard", "en", ["holes", "fillet"], "Cover plate 110 x 70 x 4 mm with 4 holes of 4.5 mm and 6 mm fillets",
     box(110, 70, 4, [(4.5, 4)], fillet=6)),
    ("s14", "standard", "fr", ["holes", "chamfer"],
     "Bloc support 50x50x50 mm avec un trou central de 20 mm et des chanfreins de 2 mm", box(50, 50, 50, [(20, 1)], chamfer=2)),
    ("s15", "standard", "fr", ["holes", "two_hole_sizes"], "Plaque 180x120x10 mm avec 2 trous de 12 mm et 4 trous de 6 mm",
     box(180, 120, 10, [(12, 2), (6, 4)])),
    ("s16", "standard", "en", ["holes", "number_words", "chamfer"], "Plate 200 x 80 x 6 mm with six 8 mm holes and 2 mm chamfers",
     box(200, 80, 6, [(8, 6)], chamfer=2)),
    ("s17", "standard", "fr", ["cylinder", "bolt_circle"], "Disque de diamètre 150 mm, épaisseur 8 mm, avec 6 trous de 6 mm",
     cyl(150, 8, [(6, 6)])),
    ("s18", "standard", "fr", ["holes", "fillet", "decimal_comma"],
     "Plaque 100x60x5 mm avec 4 trous de 5,5 mm et des congés de 4 mm", box(100, 60, 5, [(5.5, 4)], fillet=4)),
    ("s19", "standard", "en", ["holes", "chamfer"], "Block 40 x 40 x 40 mm with a 12 mm central hole and 1.5 mm chamfers",
     box(40, 40, 40, [(12, 1)], chamfer=1.5)),
    ("s20", "standard", "fr", ["holes", "two_hole_sizes", "fillet"],
     "Plaque 300x200x15 mm avec 4 trous de 16 mm, un trou central de 60 mm et des congés de 20 mm",
     box(300, 200, 15, [(16, 4), (60, 1)], fillet=20)),
    # ----------------------------------------------------------------- hard
    ("h01", "hard", "fr", ["radius_wording", "cylinder"], "Disque de rayon 40 mm, épaisseur 5 mm", cyl(80, 5)),
    ("h02", "hard", "en", ["units_inch", "holes"], "Plate 4 x 3 x 0.25 in with four 0.25 in holes",
     box(4 * IN, 3 * IN, 0.25 * IN, [(0.25 * IN, 4)])),
    ("h03", "hard", "en", ["free_wording", "holes"], "Plate 120 by 80 mm, 10 mm thick, with 4 holes of 8 mm",
     box(120, 80, 10, [(8, 4)])),
    ("h04", "hard", "fr", ["free_wording", "units_cm", "diameter_symbol"],
     "Plaque de 12 cm sur 8 cm, épaisseur 10 mm, avec 4 trous Ø8", box(120, 80, 10, [(8, 4)])),
    ("h05", "hard", "fr", ["tight_layout", "holes"], "Plaque 40x40x5 mm avec 4 trous de 12 mm", box(40, 40, 5, [(12, 4)])),
    ("h06", "hard", "fr", ["tight_layout", "bolt_circle", "two_hole_sizes"],
     "Bride diamètre 60 mm, épaisseur 8 mm, alésage central de 30 mm et 6 trous de 8 mm", cyl(60, 8, [(30, 1), (8, 6)])),
    ("h07", "hard", "en", ["number_words", "holes"], "Twelve 5 mm holes on a 200 x 100 x 6 mm plate",
     box(200, 100, 6, [(5, 12)])),
    ("h08", "hard", "fr", ["blind_holes", "free_wording"], "Bloc 70x70x30 mm percé de 4 trous de 8 mm sur 10 mm de profondeur",
     box(70, 70, 30, [(8, 4, 10)])),
    ("h09", "hard", "en", ["fillet", "free_wording", "number_words"],
     "Bracket base 120 x 40 x 10 mm, two 9 mm holes, corners rounded with a 5 mm radius", box(120, 40, 10, [(9, 2)], fillet=5)),
    ("h10", "hard", "fr", ["thread_designation", "decimal_comma"], "Plaque 100 x 100 x 10 mm, 4 trous M8 (perçage 8,5 mm)",
     box(100, 100, 10, [(8.5, 4)])),
    ("h11", "hard", "en", ["free_wording", "cylinder", "two_hole_sizes"],
     "Disc, OD 90 mm, 10 mm thick, central bore 40 mm, 5 holes of 6 mm", cyl(90, 10, [(40, 1), (6, 5)])),
    ("h12", "hard", "fr", ["same_radius_features", "fillet"], "Plaque 150x100x10 mm avec 4 trous de 10 mm et des congés de 5 mm",
     box(150, 100, 10, [(10, 4)], fillet=5)),
    # --------------------------------------------------------- out of scope
    ("o01", "out_of_scope", "fr", ["unsupported_shape"], "Équerre en L 80x60x40 mm, épaisseur 5 mm, avec 2 trous de 6 mm", None),
    ("o02", "out_of_scope", "en", ["unsupported_shape"], "Hex nut M10, 17 mm across flats, 8 mm thick", None),
    ("o03", "out_of_scope", "fr", ["unsupported_feature"], "Plaque 100x50x5 mm avec un lamage de 12 mm pour vis M6", None),
]


def main() -> None:
    assert len(T) == 50 and len({t[0] for t in T}) == 50
    out = Path(__file__).with_name("tasks.jsonl")
    with out.open("w", encoding="utf-8") as f:
        for tid, tier, lang, tags, req, gold in T:
            if gold is not None:
                gold = {"name": tid, **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in gold.items()}}
                for h in gold["holes"]:
                    h["diameter"] = round(h["diameter"], 4)
            f.write(json.dumps({"id": tid, "tier": tier, "lang": lang, "tags": tags, "request": req,
                                "expected": "reject" if gold is None else "part", "gold": gold}, ensure_ascii=False) + "\n")
    print(f"wrote {len(T)} tasks to {out}")


if __name__ == "__main__":
    main()
