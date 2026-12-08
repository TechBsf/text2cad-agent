"""Turns the verifier into training data: SFT trajectories, preference pairs and RL rewards.

    python bench/make_training_data.py --n 200 --out data/

1. Sample a reference spec (box or cylinder, holes, blind holes, fillets, chamfers, mm or cm).
2. Write the request from FR/EN templates (several phrasings per feature).
3. Get a plan that passes every reference check (reference_plan): this is the target.
4. Corrupt it with the planner errors of NoisyPlanner, execute it, and keep the verifier report.

Outputs (JSONL)
  sft.jsonl          request -> intent -> verified plan, plus repair turns: (bad plan, verifier feedback) -> fixed plan
  preferences.jsonl  {prompt, chosen, rejected, reward_chosen, reward_rejected, rejected_failure}
                     for DPO-style training or for fitting a reward model
  rewards.jsonl      every executed plan with its verifiable reward in [0, 1] (RLVR-style signal)

Only plans whose geometry passed the reference checks are used as targets, and requests that appear in the
benchmark are dropped, so the data cannot leak into the evaluation.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from text2cad.planners import NoisyPlanner, _corrupt
from text2cad.schema import DesignIntent, HoleRequirement
from text2cad.scoring import execute_local, gold_report, reference_plan, reward

HERE = Path(__file__).parent
SYSTEM = "You are a CAD agent. Return the ordered CAD tool calls (JSON) that build the requested part."

FR_NUM = {1: "un", 2: "deux", 3: "trois", 4: "quatre", 6: "six", 8: "huit"}
EN_NUM = {1: "one", 2: "two", 3: "three", 4: "four", 6: "six", 8: "eight"}


def _fmt(x: float, unit: str) -> str:
    return f"{(x / 10 if unit == 'cm' else x):g}"


def sample_spec(rng: random.Random) -> DesignIntent:
    if rng.random() < 0.6:
        L = rng.choice(range(40, 260, 10))
        W = rng.choice(range(30, min(L, 200) + 1, 10))
        H = rng.choice([4, 5, 6, 8, 10, 12, 15, 20, 30, 40])
        holes = []
        if rng.random() < 0.8:
            d = rng.choice([4, 5, 6, 6.5, 8, 9, 10, 12])
            n = rng.choice([1, 2, 4, 4, 6, 8])
            blind = H >= 20 and rng.random() < 0.3
            holes.append(HoleRequirement(diameter=d, count=n, through=not blind, depth=round(H / 2) if blind else None))
        fillet = rng.choice([None, None, 3, 5, 8]) if H <= 20 else None
        if fillet and holes and abs(fillet - holes[0].diameter / 2) < 1e-6:
            fillet = None
        chamfer = rng.choice([None, None, None, 0.5, 1, 2])
        return DesignIntent(name="plate", base="box", length=L, width=W, height=H, holes=holes,
                            fillet_radius=fillet, chamfer=chamfer)
    D = rng.choice(range(30, 220, 10))
    H = rng.choice([3, 5, 8, 10, 12, 15, 20])
    holes = []
    if rng.random() < 0.7:
        holes.append(HoleRequirement(diameter=round(D * rng.choice([0.25, 0.3, 0.4]), 0), count=1))
    if D >= 60 and rng.random() < 0.7:
        holes.append(HoleRequirement(diameter=rng.choice([5, 6, 8, 10]), count=rng.choice([3, 4, 6, 8])))
    return DesignIntent(name="flange", base="cylinder", diameter=D, height=H, holes=holes,
                        chamfer=rng.choice([None, None, 1]))


def render(spec: DesignIntent, rng: random.Random) -> str:
    fr = rng.random() < 0.5
    unit = "cm" if rng.random() < 0.15 and all(
        (v or 0) % 10 == 0 for v in (spec.length, spec.width, spec.diameter, spec.height)) else "mm"
    u = lambda x: _fmt(x, unit)  # noqa: E731
    parts = []
    if spec.base == "box":
        noun = rng.choice(["Plaque", "Bloc", "Patte", "Platine"] if fr else ["Plate", "Block", "Base plate", "Mounting plate"])
        parts.append(f"{noun} {u(spec.length)} x {u(spec.width)} x {u(spec.height)} {unit}")
    else:
        noun = rng.choice(["Bride", "Disque", "Rondelle"] if fr else ["Flange", "Disc", "Washer"])
        parts.append(f"{noun} de diamètre {u(spec.diameter)} {unit}, épaisseur {u(spec.height)} {unit}" if fr
                     else f"{noun}, diameter {u(spec.diameter)} {unit}, thickness {u(spec.height)} {unit}")
    feats = []
    for h in spec.holes:
        if h.count == 1 and spec.base == "cylinder" or (h.count == 1 and rng.random() < 0.5):
            feats.append(f"un trou central de {u(h.diameter)} {unit}" if fr else f"a central hole of {u(h.diameter)} {unit}")
            continue
        n = (FR_NUM if fr else EN_NUM).get(h.count, str(h.count)) if rng.random() < 0.3 else str(h.count)
        if h.count == 1:
            n = "un" if fr else "one"
        pl = "s" if h.count > 1 else ""
        if fr:
            s = f"{n} trou{pl}{' borgne' + pl if not h.through else ''} de {u(h.diameter)} {unit}"
            if not h.through:
                s += f", profondeur {u(h.depth)} {unit}"
        else:
            s = f"{n} {'blind ' if not h.through else ''}hole{pl} of {u(h.diameter)} {unit}"
            if not h.through:
                s += f", depth {u(h.depth)} {unit}"
        feats.append(s)
    if spec.fillet_radius:
        feats.append(f"des congés de {u(spec.fillet_radius)} {unit}" if fr else f"{u(spec.fillet_radius)} {unit} fillets")
    if spec.chamfer:
        feats.append(f"des chanfreins de {u(spec.chamfer)} {unit}" if fr else f"{u(spec.chamfer)} {unit} chamfers")
    if feats:
        joiner = " et " if fr else " and "
        lead = " avec " if fr else " with "
        body = ", ".join(feats[:-1]) + joiner + feats[-1] if len(feats) > 1 else feats[0]
        parts.append(lead + body)
    return "".join(parts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="data")
    args = ap.parse_args()
    rng = random.Random(args.seed)
    bench_requests = {json.loads(x)["request"] for x in (HERE / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if x}

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sft, prefs, rewards, kept, skipped = [], [], [], 0, 0
    while kept < args.n:
        spec = sample_spec(rng)
        request = render(spec, rng)
        if request in bench_requests:
            skipped += 1
            continue
        good = reference_plan(spec)
        if good is None:  # no valid layout for this spec: not a training target
            skipped += 1
            continue
        kept += 1
        intent_json = spec.model_dump_json(exclude={"name", "supported", "unsupported_reason"}, exclude_none=True)
        good_json = good.model_dump_json()
        rewards.append({"request": request, "plan": json.loads(good_json), "reward": 1.0})
        sft.append({"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": request},
                                 {"role": "assistant", "content": json.dumps({"intent": json.loads(intent_json),
                                                                              "plan": json.loads(good_json)})}]})
        # rejected plans: the errors LLM planners make, scored by the same verifier
        for mode in rng.sample(NoisyPlanner.MODES, 2):
            bad = _corrupt(good, mode, rng)
            m, err = execute_local(bad)
            rep = gold_report(spec, m, err)
            r = reward(rep)
            rewards.append({"request": request, "plan": json.loads(bad.model_dump_json()), "reward": round(r, 3),
                            "injected": mode})
            if rep.passed:  # corruption was harmless for this part (e.g. square plate with swapped axes)
                continue
            prefs.append({"prompt": request, "chosen": good_json, "rejected": bad.model_dump_json(),
                          "reward_chosen": 1.0, "reward_rejected": round(r, 3), "rejected_failure": mode,
                          "verifier_feedback": rep.feedback()})
            if len(prefs) % 2 == 0:  # repair trajectory: the agent sees its failed plan and the verifier's feedback
                sft.append({"messages": [
                    {"role": "system", "content": SYSTEM}, {"role": "user", "content": request},
                    {"role": "assistant", "content": json.dumps({"intent": json.loads(intent_json), "plan": json.loads(bad.model_dump_json())})},
                    {"role": "user", "content": "The verifier rejected the part:\n" + rep.feedback() + "\nFix the plan."},
                    {"role": "assistant", "content": json.dumps({"plan": json.loads(good_json)})}]})

    for name, rows in (("sft", sft), ("preferences", prefs), ("rewards", rewards)):
        with (out / f"{name}.jsonl").open("w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{kept} specs ({skipped} skipped): {len(sft)} SFT examples, {len(prefs)} preference pairs, {len(rewards)} scored plans")


if __name__ == "__main__":
    main()
