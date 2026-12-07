import pytest

from text2cad.planners import NoisyPlanner, RulePlanner
from text2cad.schema import CadPlan

P = RulePlanner()


@pytest.mark.parametrize("request_, expected", [
    ("Plaque de fixation 120x80x10 mm avec 4 trous de 8 mm et des congés de 5 mm",
     dict(base="box", length=120, width=80, height=10, fillet_radius=5, holes=[(8, 4)])),
    ("Bloc de 6 x 4 x 2 cm avec un trou central de 1 cm",
     dict(base="box", length=60, width=40, height=20, holes=[(10, 1)])),
    ("Bride cylindrique de diamètre 120 mm, épaisseur 15 mm, avec un alésage central de 50 mm et 6 trous de 10 mm",
     dict(base="cylinder", diameter=120, height=15, holes=[(10, 6), (50, 1)])),
    ("Mounting plate 150 x 100 x 12 mm with four 10 mm holes",
     dict(base="box", length=150, width=100, height=12, holes=[(10, 4)])),
    ("Patte 90x30x6 mm avec 2 trous de 6,5 mm", dict(base="box", length=90, width=30, height=6, holes=[(6.5, 2)])),
])
def test_understand(request_, expected):
    intent = P.understand(request_)
    holes = expected.pop("holes")
    for k, v in expected.items():
        assert getattr(intent, k) == pytest.approx(v), k
    assert sorted((h.diameter, h.count) for h in intent.holes) == sorted(holes)


def test_blind_holes():
    intent = P.understand("Bloc 80x50x40 mm avec 2 trous borgnes de 10 mm, profondeur 20 mm")
    assert intent.holes[0].through is False and intent.holes[0].depth == 20


def test_unreadable_request_raises():
    with pytest.raises(ValueError):
        P.understand("fais-moi une jolie pièce")


def test_noisy_planner_is_deterministic():
    req = "Plaque 120x80x10 mm avec 4 trous de 8 mm"
    plans = []
    for _ in range(2):
        n = NoisyPlanner(RulePlanner(), p=1.0, seed=7)
        plans.append(n.plan(n.understand(req)))
    assert isinstance(plans[0], CadPlan) and plans[0] == plans[1]
