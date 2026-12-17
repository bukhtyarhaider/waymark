import math
import random
import statistics


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def cubic_bezier(p0: float, p1: float, p2: float, p3: float, s: float) -> float:
    inv = 1.0 - s
    return (
        inv * inv * inv * p0
        + 3.0 * inv * inv * s * p1
        + 3.0 * inv * s * s * p2
        + s * s * s * p3
    )


def rand_normal(mean: float = 0.0, std: float = 1.0) -> float:
    return random.gauss(mean, max(std, 1e-6))


def fit_model_from_take(points, clicks, base_model):
    model = dict(base_model)
    if len(points) < 6 or not clicks:
        return model
    speeds, arcs, dwells, pauses = [], [], [], []
    prev_t = points[0]["t"]
    for idx, click in enumerate(clicks):
        ct = click["t"]
        seg = [p for p in points if prev_t <= p["t"] <= ct]
        if len(seg) >= 4:
            end_i = len(seg) - 1
            while end_i > 1:
                dt = max(1.0, seg[end_i]["t"] - seg[end_i - 1]["t"])
                d = math.hypot(seg[end_i]["x"] - seg[end_i - 1]["x"], seg[end_i]["y"] - seg[end_i - 1]["y"])
                if (d / dt) * 1000.0 > 65.0 or (ct - seg[end_i - 1]["t"]) > 650.0:
                    break
                end_i -= 1
            dwells.append(clamp(ct - seg[end_i]["t"], 25.0, 600.0))
            start_i = 0
            if idx > 0:
                while start_i < end_i - 1:
                    dt = max(1.0, seg[start_i + 1]["t"] - seg[start_i]["t"])
                    d = math.hypot(seg[start_i + 1]["x"] - seg[start_i]["x"], seg[start_i + 1]["y"] - seg[start_i]["y"])
                    if (d / dt) * 1000.0 > 65.0 or (seg[start_i + 1]["t"] - prev_t) > 650.0:
                        break
                    start_i += 1
                pauses.append(clamp(seg[start_i]["t"] - prev_t, 30.0, 600.0))
            core = seg[start_i : end_i + 1]
            if len(core) >= 4:
                p0, p1 = core[0], core[-1]
                chord = math.hypot(p1["x"] - p0["x"], p1["y"] - p0["y"])
                mt = p1["t"] - p0["t"]
                if chord >= 24.0 and mt >= 40.0:
                    path_len = sum(
                        math.hypot(core[k]["x"] - core[k - 1]["x"], core[k]["y"] - core[k - 1]["y"])
                        for k in range(1, len(core))
                    )
                    speeds.append(clamp((path_len / mt) * 1000.0, 140.0, 3000.0))
                    nx = -(p1["y"] - p0["y"]) / chord
                    ny = (p1["x"] - p0["x"]) / chord
                    signed = 0.0
                    for p in core:
                        perp = (p["x"] - p0["x"]) * nx + (p["y"] - p0["y"]) * ny
                        if abs(perp) > abs(signed):
                            signed = perp
                    arcs.append(clamp(signed / chord, -0.4, 0.4))
        prev_t = ct
    if speeds:
        med = statistics.median(speeds)
        model["medianSpeedPxS"] = round(med)
        ratio = clamp(680.0 / max(med, 140.0), 0.45, 2.2)
        model["fittsSlopeMs"] = round(base_model["fittsSlopeMs"] * 0.4 + (145.0 * ratio) * 0.6)
    if arcs:
        model["arcMeanRatio"] = round(statistics.mean(arcs), 3)
        if len(arcs) >= 2:
            model["arcStdRatio"] = round(clamp(statistics.pstdev(arcs), 0.045, 0.24), 3)
    if dwells:
        model["preClickDwellMs"] = round(statistics.mean(dwells))
    if pauses:
        model["interStepPauseMs"] = round(statistics.mean(pauses))
    return model


def generate_segment(src, dst, model, style, screen_w, screen_h):
    d = math.hypot(dst[0] - src[0], dst[1] - src[1])
    if d < 2.0:
        return [(dst[0], dst[1], 0.025)]
    step_s = 0.014
    if style == "rigid":
        speed = clamp(float(model.get("medianSpeedPxS", 680)), 240.0, 1800.0)
        mt = clamp(d / speed, 0.09, 1.8)
        n = max(2, round(mt / step_s))
        return [
            (src[0] + (dst[0] - src[0]) * (i / n), src[1] + (dst[1] - src[1]) * (i / n), mt / n)
            for i in range(1, n + 1)
        ]

    is_smarter = style == "smarter"
    is_explore = style == "explore"
    speed_mult = 1.18 if is_smarter else (0.96 if is_explore else 1.0)
    arc_mult = 0.58 if is_smarter else (1.65 if is_explore else 1.0)
    fitts_id = math.log2(d / 44.0 + 1.0)
    base_mt = float(model.get("fittsInterceptMs", 120)) + float(model.get("fittsSlopeMs", 145)) * fitts_id
    mt = clamp(base_mt * rand_normal(1.0, 0.12 if is_explore else 0.09) / speed_mult, 130.0, 1900.0) / 1000.0

    ux = (dst[0] - src[0]) / d
    uy = (dst[1] - src[1]) / d
    nx, ny = -uy, ux

    arc_mean = float(model.get("arcMeanRatio", 0.06)) * (0.25 if is_explore else 1.0)
    arc_std = max(float(model.get("arcStdRatio", 0.08)), 0.05) * arc_mult
    arc_ratio = rand_normal(arc_mean, arc_std)
    if is_explore and abs(arc_ratio) < 0.07:
        arc_ratio = random.choice([-1.0, 1.0]) * random.uniform(0.08, 0.2)
    arc_ratio = clamp(arc_ratio, -0.35, 0.35)

    bend = arc_ratio * d * 1.32
    t1 = clamp(rand_normal(0.32, 0.05), 0.18, 0.45)
    t2 = clamp(rand_normal(0.68, 0.05), 0.55, 0.84)
    c1 = (src[0] + (dst[0] - src[0]) * t1 + nx * bend * rand_normal(0.95, 0.2),
          src[1] + (dst[1] - src[1]) * t1 + ny * bend * rand_normal(0.95, 0.2))
    c2 = (src[0] + (dst[0] - src[0]) * t2 + nx * bend * rand_normal(0.7, 0.25),
          src[1] + (dst[1] - src[1]) * t2 + ny * bend * rand_normal(0.7, 0.25))

    skew = clamp(rand_normal(0.98, 0.09), 0.78, 1.24)
    jitter = float(model.get("jitterPx", 0.9)) * (0.6 if is_smarter else (1.35 if is_explore else 1.0))
    ou = 0.0
    n = max(5, round(mt / step_s))
    dt = mt / n
    frames = []
    for i in range(1, n + 1):
        u = i / n
        su = clamp(u ** skew, 0.0, 1.0)
        s = su * su * su * (10.0 + su * (-15.0 + 6.0 * su))
        ou = ou * 0.84 + rand_normal(0.0, jitter * 0.65)
        env = math.sin(math.pi * u)
        x = clamp(cubic_bezier(src[0], c1[0], c2[0], dst[0], s) + nx * ou * env, 2.0, screen_w - 2.0)
        y = clamp(cubic_bezier(src[1], c1[1], c2[1], dst[1], s) + ny * ou * env, 2.0, screen_h - 2.0)
        frames.append((x, y, dt))
    return frames
