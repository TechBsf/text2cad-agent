"""Builds docs/demo.gif from a real agent run (rule-based planner, offline).

    python docs/make_demo_gif.py

The left panel shows the part after each MCP tool call, the right panel the agent's log:
intent, plan, tool calls, verifier checks, re-plan from the feedback, export.
"""
from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path

import cadquery as cq
import cairosvg
from mcp import Client
from PIL import Image, ImageDraw, ImageFont

from text2cad import cad_tools as ct
from text2cad.agent import CadAgent
from text2cad.mcp_server import server
from text2cad.planners import RulePlanner
from text2cad.verifier import verify

REQUEST = "Bride diamètre 60 mm, épaisseur 8 mm, alésage central de 30 mm et 6 trous de 8 mm"
W, H, PW = 1100, 520, 430
NAVY, GOLD, GREEN, RED, GREY, INK = (19, 39, 79), (201, 162, 39), (30, 140, 70), (190, 40, 40), (110, 110, 110), (25, 25, 25)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(size, bold=False):
    try:
        return ImageFont.truetype(BOLD if bold else FONT, size)
    except OSError:
        return ImageFont.load_default()


def render(part: cq.Workplane | None) -> Image.Image:
    img = Image.new("RGB", (PW, 360), "white")
    if part is None:
        return img
    svg = cq.exporters.getSVG(part.val(), opts={"width": PW, "height": 360, "marginLeft": 30, "marginTop": 30,
                                                  "projectionDir": (0.6, -1.0, 1.1), "showAxes": False,
                                                  "showHidden": False, "strokeColor": NAVY, "strokeWidth": 0.9})
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=PW, output_height=360, background_color="white")
    return Image.open(io.BytesIO(png)).convert("RGB")


def frame(part_img: Image.Image, caption: str, lines: list[tuple[str, tuple]], status: tuple[str, tuple] | None) -> Image.Image:
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 54], fill=NAVY)
    d.text((18, 9), "text2cad-agent", font=font(20, True), fill=GOLD)
    d.text((18, 32), "request: " + REQUEST, font=font(14), fill="white")
    im.paste(part_img, (16, 90))
    d.text((24, 68), caption, font=font(14, True), fill=NAVY)
    d.line([(PW + 30, 66), (PW + 30, H - 16)], fill=(220, 220, 220), width=2)
    y = 70
    for text, col in lines[-20:]:
        d.text((PW + 46, y), text, font=font(13), fill=col)
        y += 21
    if status:
        d.rounded_rectangle([16, H - 60, PW + 10, H - 18], radius=8, outline=status[1], width=3)
        d.text((30, H - 50), status[0], font=font(16, True), fill=status[1])
    return im


async def main(out: Path) -> None:
    async with Client(server) as client:
        st = await CadAgent(RulePlanner(), client, max_attempts=3).run(REQUEST)
    intent = st["intent"]
    planner = RulePlanner()
    frames: list[tuple[Image.Image, int]] = []
    log: list[tuple[str, tuple]] = []
    blank = render(None)
    holes = ", ".join(f"{h.count}x Ø{h.diameter:g}" for h in intent.holes)
    log += [("understand -> DesignIntent", NAVY), (f"  cylinder Ø{intent.diameter:g} x {intent.height:g} mm", INK),
            (f"  holes: {holes}", INK)]
    frames.append((frame(blank, "", log, None), 1600))

    feedback = None
    for a in range(len(st["attempts_log"])):
        plan = planner.plan(intent, feedback, a)
        log.append((f"plan (attempt {a + 1}) -> {len(plan.steps)} MCP tool calls", NAVY))
        if feedback:
            log.append(("  holes moved: bolt circle 0.65 R -> 0.75 R", GOLD))
        part = None
        for step in plan.steps:
            args = step.model_dump(exclude={"tool"})
            part = getattr(ct, step.tool)(**args) if step.tool.startswith("create_") else getattr(ct, step.tool)(part, **args)
            short = {"create_cylinder": f"create_cylinder(r={args.get('radius', 0):g}, h={args.get('height', 0):g})",
                     "add_holes": f"add_holes(d={args.get('diameter', 0):g}, n={len(args.get('positions', []))})"}.get(step.tool, step.tool)
            log.append(("  " + short, GREY))
            frames.append((frame(render(part), f"attempt {a + 1}: {step.tool}", log, None), 700))
        rep = verify(intent, ct.measure(part))
        log.append(("verify (measured geometry vs intent)", NAVY))
        for c in rep.checks:
            log.append((("  ok   " if c.passed else "  FAIL ") + c.name, GREEN if c.passed else RED))
        if not rep.passed:
            for c in rep.checks:
                if not c.passed:
                    log.append(("    " + c.detail.split(" (")[0] + ", minimum 1 mm", RED))
            log.append(("feedback -> re-plan", GOLD))
            frames.append((frame(render(part), f"attempt {a + 1}: rejected", log, ("REJECTED: hole 0.5 mm from the bore", RED)), 3200))
            feedback = rep.feedback()
        else:
            log.append(("export -> flange.step / .stl", NAVY))
            ok = (f"ACCEPTED: {len(rep.checks)}/{len(rep.checks)} checks, attempt {a + 1}", GREEN)
            frames.append((frame(render(part), f"attempt {a + 1}: accepted", log, ok), 4200))

    imgs = [f for f, _ in frames]
    imgs[0].save(out, save_all=True, append_images=imgs[1:], duration=[ms for _, ms in frames], loop=0, optimize=True)
    print(f"{out}: {len(imgs)} frames, status={st['status']}, attempts={len(st['attempts_log'])}")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("demo.gif")))
