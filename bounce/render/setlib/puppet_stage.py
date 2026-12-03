"""puppet_stage: a wooden puppet stage floating in the clouds (saved set; metadata in puppet_stage.json).

Dark wooden boards, red velvet curtains across the back and both sides with gold valance, gold footlights along the
front edge, and puffy lavender clouds all around under the stage. Actors stand on the boards around the origin; the
curtain is behind them (-y). The camera comes from +y.

Made for "Everyone Has A String On Their Back" (2026-12-03). The reference uses a deep purple nebula sky: the beat
sets that with a "look" override (see the plan), this set only builds the stage.
"""
import math

import proplib
from sets import Batch, mat, emit_mat, _noise_mat


def build(rng, lk):
    boards = _noise_mat("ps_boards", "#7a4324", "#66381d", scale=5.0, rough=0.55, bump=0.12, detail=2)
    B = Batch("ps_stage")
    B.box((0, 0, -0.6), (46, 22, 1.2), boards)                        # the platform, top surface at z = 0
    B.box((0, 11.2, -0.1), (46.6, 0.5, 0.25), mat("ps_trim", "#d4a017", 0.3))   # gold lip at the front edge
    B.build()

    red = mat("ps_velvet", "#9b1b1f", 0.8)
    dark = mat("ps_velvet_dark", "#5c0f12", 0.8)
    gold = mat("ps_gold", "#d4a017", 0.3)
    C = Batch("ps_curtains")
    C.box((0, -12.4, 11), (50, 1.0, 22), red)                         # back curtain
    for k in range(-12, 13, 2):                                      # velvet folds
        C.box((k * 2.0, -11.8, 11), (0.9, 0.8, 22), dark)
    C.box((0, -11.8, 21.6), (50, 1.4, 2.6), gold)                    # gold valance
    for sx in (-1, 1):                                               # side curtains
        C.box((sx * 23.6, -1.0, 11), (1.2, 22, 22), red)
        for k in range(-5, 6, 2):
            C.box((sx * 23.6, -1.0 + k * 2.0, 11), (1.4, 0.8, 22), dark)
        C.box((sx * 23.6, -1.0, 21.6), (1.6, 22.5, 2.6), gold)
    C.build()

    glow = emit_mat("ps_footlight", "#ffd27a", 2.5)
    F = Batch("ps_lights")
    for x in range(-20, 21, 4):                                      # footlights along the front edge
        F.box((x, 10.8, 0.45), (1.1, 0.6, 0.5), glow)
    F.build()

    cloud = "#cfc3f0"                                                # lavender clouds under and around the stage
    for i in range(46):
        a = rng.uniform(0, 6.283)
        r = rng.uniform(14, 60)
        x = r * (1.2 if i % 2 else 1.0) * math.cos(a) * 1.4
        y = math.sin(a) * r * 0.6 + 4.0
        z = rng.uniform(-9.0, -3.0)
        for k in range(3):
            kit = proplib.Kit("ps_cloud%d_%d" % (i, k))
            rr = rng.uniform(3.0, 6.0)
            kit.sphere(rr, (rng.uniform(-3, 3), rng.uniform(-2, 2), rng.uniform(-1, 1)), cloud, scale=(1.4, 1.2, 0.8))
            kit.root.location = (x + rng.uniform(-6, 6), y + rng.uniform(-4, 4), z)
