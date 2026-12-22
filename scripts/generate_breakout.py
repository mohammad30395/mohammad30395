#!/usr/bin/env python3
"""Generate an animated GitHub-dark-mode multi-ball dual-paddle Contribution Breakout graphic."""

import argparse
import datetime
import json
import math
import os
import random
import sys
import urllib.error
import urllib.request

# Canvas & layout geometry (matches 900px profile banner width)
CANVAS_W = 900.0
CANVAS_H = 320.0

ARENA_X0 = 50.0
ARENA_X1 = 858.0
ARENA_Y0 = 58.0
ARENA_Y1 = 298.0
MID_X = (ARENA_X0 + ARENA_X1) / 2.0  # 454.0

MAX_COLS = 53
ROWS = 7
CELL_SIZE = 12.0
CELL_GAP = 3.0
CELL_PITCH = CELL_SIZE + CELL_GAP

GRID_X0 = 58.0
GRID_Y0 = 74.0  # 16px upper corridor above row 0 so balls can break through

# Dual coordinated paddles (strictly non-overlapping across MID_X)
PADDLE_W = 86.0
PADDLE_H = 8.0
PADDLE_Y = 278.0
PADDLE_MARGIN = 4.0
PADDLE_GAP = 10.0  # Minimum 10px separation buffer between left and right paddles

LEFT_MIN_X = ARENA_X0 + PADDLE_MARGIN + PADDLE_W / 2.0          # 97.0 (left edge 54.0)
LEFT_MAX_X = MID_X - PADDLE_GAP / 2.0 - PADDLE_W / 2.0          # 406.0 (right edge 449.0)
RIGHT_MIN_X = MID_X + PADDLE_GAP / 2.0 + PADDLE_W / 2.0         # 502.0 (left edge 459.0)
RIGHT_MAX_X = ARENA_X1 - PADDLE_MARGIN - PADDLE_W / 2.0         # 811.0 (right edge 854.0)

LEFT_HOME_X = (ARENA_X0 + MID_X) / 2.0                          # 252.0
RIGHT_HOME_X = (MID_X + ARENA_X1) / 2.0                         # 656.0
MAX_PADDLE_SPEED = 2050.0

# Fast arcade 3-ball physics (~1.8x faster)
BALL_R = 4.5
BALL_SPEED = 530.0
SIM_DT = 1.0 / 240.0

BALL_CONFIGS = [
    {
        "name": "emerald",
        "rim": "#39d353",
        "trail": "#39d353",
        "grad_id": "ballEmerald",
        "core_tint": "#dcffe4",
        "home_side": "left",
        "mount_dx": -12.0,
        "launch_t": 0.00,
        "launch_deg": -24.0,
    },
    {
        "name": "cyan",
        "rim": "#58a6ff",
        "trail": "#58a6ff",
        "grad_id": "ballCyan",
        "core_tint": "#dbeafe",
        "home_side": "right",
        "mount_dx": 0.0,
        "launch_t": 0.40,
        "launch_deg": 27.0,
    },
    {
        "name": "violet",
        "rim": "#a371f7",
        "trail": "#a371f7",
        "grad_id": "ballViolet",
        "core_tint": "#f3e8ff",
        "home_side": "left",
        "mount_dx": 12.0,
        "launch_t": 0.80,
        "launch_deg": 32.0,
    },
]

# GitHub Dark Default palette
BG_COLOR = "#0d1117"
ARENA_BG = "#0a0e14"
BORDER_COLOR = "#30363d"
SUBTLE_BORDER = "#21262d"
TEXT_PRIMARY = "#e6edf3"
TEXT_MUTED = "#8b949e"

LEVEL_COLORS = {
    0: "#161b22",
    1: "#0e4429",
    2: "#006d32",
    3: "#26a641",
    4: "#39d353",
}

GRAPHQL_LEVEL_MAP = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}

MONTH_ABBR = [
    "", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          firstDay
          contributionDays {
            date
            contributionCount
            contributionLevel
            weekday
          }
        }
      }
    }
  }
}
"""


def clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def fetch_github_contributions(username: str, token: str):
    """Fetch last-year contribution calendar from GitHub GraphQL API."""
    payload = json.dumps({
        "query": GRAPHQL_QUERY,
        "variables": {"login": username},
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "contribution-breakout",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=20) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    if "errors" in body and body["errors"]:
        raise RuntimeError(f"GitHub GraphQL error: {body['errors']}")

    user = (body.get("data") or {}).get("user")
    if not user:
        raise RuntimeError(f"GitHub user '{username}' not found.")

    calendar = user["contributionsCollection"]["contributionCalendar"]
    total = int(calendar.get("totalContributions", 0))

    raw_days = []
    for week in calendar.get("weeks", []):
        for day in week.get("contributionDays", []):
            d = datetime.date.fromisoformat(day["date"])
            count = int(day.get("contributionCount", 0))
            lvl = GRAPHQL_LEVEL_MAP.get(day.get("contributionLevel", "NONE"), 0)
            if count > 0 and lvl == 0:
                lvl = 1
            raw_days.append((d, count, lvl))

    return build_mon_sun_grid(raw_days, total)


def generate_mock_contributions(seed: int = 42):
    """Generate realistic deterministic contribution calendar data (53 weeks, Mon-Sun)."""
    rng = random.Random(seed)
    today = datetime.date.today()
    end_sunday = today + datetime.timedelta(days=(6 - today.weekday()))
    start_monday = end_sunday - datetime.timedelta(days=MAX_COLS * 7 - 1)

    burst_centers = [6, 14, 21, 31, 39, 46, 50]

    raw_days = []
    total = 0
    for day_offset in range(MAX_COLS * 7):
        d = start_monday + datetime.timedelta(days=day_offset)
        if d > today:
            continue

        week_idx = day_offset // 7
        dow = d.weekday()  # 0=Mon .. 6=Sun

        in_burst = any(abs(week_idx - bc) <= 1 for bc in burst_centers)
        base_prob = 0.54 if dow < 5 else 0.36
        if in_burst:
            base_prob += 0.24
        if week_idx >= MAX_COLS - 6:
            base_prob += 0.14

        if rng.random() < min(base_prob, 0.90):
            roll = rng.random()
            if in_burst and roll > 0.58:
                level = 4 if roll > 0.80 else 3
            elif roll > 0.86:
                level = 4
            elif roll > 0.64:
                level = 3
            elif roll > 0.34:
                level = 2
            else:
                level = 1

            count_ranges = {1: (1, 2), 2: (3, 5), 3: (6, 9), 4: (10, 16)}
            lo, hi = count_ranges[level]
            count = rng.randint(lo, hi)
        else:
            level = 0
            count = 0

        total += count
        raw_days.append((d, count, level))

    return build_mon_sun_grid(raw_days, total)


def build_mon_sun_grid(raw_days, total_contributions: int):
    """Map dated contribution entries into a <=53-col x 7-row (Mon-Sun) grid."""
    if not raw_days:
        grid = [[0 for _ in range(ROWS)] for _ in range(MAX_COLS)]
        return grid, [], 0

    raw_days.sort(key=lambda item: item[0])
    min_date = raw_days[0][0]
    max_date = raw_days[-1][0]

    end_monday = max_date - datetime.timedelta(days=max_date.weekday())
    start_monday = end_monday - datetime.timedelta(days=(MAX_COLS - 1) * 7)

    actual_start_monday = min_date - datetime.timedelta(days=min_date.weekday())
    if actual_start_monday > start_monday:
        start_monday = actual_start_monday

    num_cols = min(MAX_COLS, ((end_monday - start_monday).days // 7) + 1)
    grid = [[0 for _ in range(ROWS)] for _ in range(num_cols)]
    col_dates = [[] for _ in range(num_cols)]

    for d, _count, lvl in raw_days:
        delta = (d - start_monday).days
        if delta < 0:
            continue
        c = delta // 7
        r = d.weekday()
        if 0 <= c < num_cols and 0 <= r < ROWS:
            grid[c][r] = lvl
            col_dates[c].append(d)

    month_labels = []
    last_month = None
    last_col = -99
    for c in range(num_cols):
        dates = col_dates[c]
        if not dates:
            continue
        first_of_month = [d for d in dates if d.day == 1]
        if first_of_month:
            m = first_of_month[0].month
        elif c == 0:
            m = dates[0].month
        else:
            continue

        if m != last_month:
            if c - last_col < 3 and month_labels:
                if last_col == 0:
                    month_labels.pop()
                else:
                    continue
            month_labels.append((c, MONTH_ABBR[m]))
            last_month = m
            last_col = c

    return grid, month_labels, total_contributions


def brick_rect(col: int, row: int, grid_x0: float):
    x = grid_x0 + col * CELL_PITCH
    y = GRID_Y0 + row * CELL_PITCH
    return x, y, x + CELL_SIZE, y + CELL_SIZE


def reflect_in_bounds(val: float, lo: float, hi: float) -> float:
    """Fold a coordinate repeatedly across walls [lo, hi] like billiard reflections."""
    span = hi - lo
    if span <= 0:
        return lo
    shifted = (val - lo) % (2.0 * span)
    if shifted > span:
        shifted = 2.0 * span - shifted
    return lo + shifted


def normalize_ball_velocity(vx: float, vy: float) -> tuple[float, float]:
    """Maintain constant BALL_SPEED while preventing shallow horizontal or vertical stalls."""
    min_vy = 0.38 * BALL_SPEED
    min_vx = 0.14 * BALL_SPEED
    if abs(vy) < min_vy:
        vy = math.copysign(min_vy, vy if vy != 0 else 1.0)
    if abs(vx) < min_vx:
        vx = math.copysign(min_vx, vx if vx != 0 else 1.0)
    mag = math.hypot(vx, vy)
    return (vx / mag * BALL_SPEED, vy / mag * BALL_SPEED)


def simulate_breakout(grid, grid_x0: float, target_duration: float = 18.5, seed: int = 42):
    """Run deterministic 240Hz 3-ball + dual-paddle Breakout simulation."""
    rng = random.Random(seed)
    num_cols = len(grid)

    active = {}
    for c in range(num_cols):
        for r in range(ROWS):
            if grid[c][r] > 0:
                active[(c, r)] = grid[c][r]

    min_bx = ARENA_X0 + BALL_R + 1.0
    max_bx = ARENA_X1 - BALL_R - 1.0
    min_by = ARENA_Y0 + BALL_R + 1.0
    impact_y = PADDLE_Y - BALL_R

    paddles = {
        "left": {
            "x": LEFT_HOME_X,
            "home_x": LEFT_HOME_X,
            "min_x": LEFT_MIN_X,
            "max_x": LEFT_MAX_X,
            "samples": [(0.0, LEFT_HOME_X)],
            "hit_times": [],
            "locked_ball": None,
            "aim_px": LEFT_HOME_X,
        },
        "right": {
            "x": RIGHT_HOME_X,
            "home_x": RIGHT_HOME_X,
            "min_x": RIGHT_MIN_X,
            "max_x": RIGHT_MAX_X,
            "samples": [(0.0, RIGHT_HOME_X)],
            "hit_times": [],
            "locked_ball": None,
            "aim_px": RIGHT_HOME_X,
        },
    }

    balls = []
    for idx, cfg in enumerate(BALL_CONFIGS):
        px0 = paddles[cfg["home_side"]]["x"] + cfg["mount_dx"]
        rad = math.radians(cfg["launch_deg"])
        balls.append({
            "idx": idx,
            "cfg": cfg,
            "state": "FLYING" if cfg["launch_t"] <= 0.0 else "WAITING",
            "x": px0,
            "y": impact_y,
            "vx": BALL_SPEED * math.sin(rad),
            "vy": -BALL_SPEED * math.cos(rad),
            "vertices": [(0.0, px0, impact_y)],
            "last_mount_sample_t": 0.0,
            "catch_side": cfg["home_side"],
            "catch_dx": cfg["mount_dx"],
        })

    brick_hits = {}
    zone_order = [0.08, 0.92, 0.28, 0.72, 0.16, 0.84, 0.42, 0.58, 0.05, 0.95, 0.35, 0.65]
    rally_counter = 0

    def predict_landing(b):
        """Return (dt_rem, x_intercept, side) for a descending ball."""
        dt_rem = max((impact_y - b["y"]) / max(b["vy"], 1e-4), 0.005)
        x_int = reflect_in_bounds(b["x"] + b["vx"] * dt_rem, min_bx, max_bx)
        side = "left" if x_int <= MID_X else "right"
        return dt_rem, x_int, side

    def deconflict_downward_ball(b):
        """Steer downward bounce cleanly away from the center seam and impossible same-half splits."""
        if b["vy"] <= 0:
            return
        base_ang = math.atan2(b["vx"], b["vy"])
        # Sweep 25 candidate angles across [-64, +64] deg, ordered by closeness to natural reflection
        grid_angs = [math.radians(deg) for deg in range(-64, 65, 5) if abs(deg) >= 10]
        grid_angs.sort(key=lambda a: min(abs(a - base_ang), abs(a + base_ang) + 0.08))
        candidates = [base_ang] + grid_angs

        other_by_side = {"left": [], "right": []}
        for ob in balls:
            if ob["idx"] != b["idx"] and ob["state"] == "FLYING" and ob["vy"] > 0:
                odt, ox, oside = predict_landing(ob)
                opad = paddles[oside]
                other_by_side[oside].append((odt, clamp(ox, opad["min_x"], opad["max_x"])))

        max_rad = math.radians(65.0)
        best_fallback = None
        best_slack = -1e9

        for cand in candidates:
            ang = clamp(cand, -max_rad, max_rad)
            if abs(ang) < math.radians(10.0):
                ang = math.copysign(math.radians(10.0), ang if ang != 0 else 1.0)
            cvx = BALL_SPEED * math.sin(ang)
            cvy = BALL_SPEED * math.cos(ang)
            dt_rem = max((impact_y - b["y"]) / max(cvy, 1e-4), 0.005)
            x_int = reflect_in_bounds(b["x"] + cvx * dt_rem, min_bx, max_bx)

            if abs(x_int - MID_X) < 6.5:
                continue

            side = "left" if x_int <= MID_X else "right"
            pad = paddles[side]
            req_px = clamp(x_int, pad["min_x"], pad["max_x"])

            # Verify chronological chain of arrivals on this paddle from (0.0, pad["x"])
            chain = sorted(other_by_side[side] + [(dt_rem, req_px)], key=lambda item: item[0])
            curr_t = 0.0
            curr_x = pad["x"]
            min_chain_slack = 1e9
            for arr_t, arr_px in chain:
                avail = MAX_PADDLE_SPEED * max(arr_t - curr_t, 0.0) * 0.90
                need = max(0.0, abs(arr_px - curr_x) - PADDLE_W * 0.34)
                min_chain_slack = min(min_chain_slack, avail - need)
                curr_t = arr_t
                curr_x = arr_px

            if min_chain_slack >= 0.0:
                b["vx"], b["vy"] = cvx, cvy
                return
            if min_chain_slack > best_slack:
                best_slack = min_chain_slack
                best_fallback = (cvx, cvy)

        if best_fallback is not None:
            b["vx"], b["vy"] = best_fallback

    def choose_aim_px(side: str, x_int: float, second_x_int=None):
        """Pick paddle center X in its half to aim rebound at remaining active bricks."""
        nonlocal rally_counter
        pad = paddles[side]
        if active:
            preferred_frac = zone_order[rally_counter % len(zone_order)]
            rally_counter += 1
            preferred_x = ARENA_X0 + preferred_frac * (ARENA_X1 - ARENA_X0)

            best_score = float("inf")
            chosen_angle = None
            max_aim_rad = math.radians(63.0)
            for (c, r) in active:
                rx0, ry0, rx1, ry1 = brick_rect(c, r, grid_x0)
                cx = (rx0 + rx1) / 2.0
                cy = (ry0 + ry1) / 2.0
                angle = math.atan2(cx - x_int, max(impact_y - cy, 1.0))
                if abs(angle) <= max_aim_rad:
                    exposed_bonus = 0.0 if (c, r + 1) not in active else 30.0
                    score = abs(cx - preferred_x) + exposed_bonus + rng.uniform(-10.0, 10.0)
                    if score < best_score:
                        best_score = score
                        chosen_angle = angle

            if chosen_angle is None:
                (c, r) = min(active.keys(), key=lambda cr: abs((grid_x0 + cr[0] * CELL_PITCH) - preferred_x))
                cx = grid_x0 + c * CELL_PITCH + CELL_SIZE / 2.0
                cy = GRID_Y0 + r * CELL_PITCH + CELL_SIZE / 2.0
                chosen_angle = clamp(math.atan2(cx - x_int, max(impact_y - cy, 1.0)), -max_aim_rad, max_aim_rad)
        else:
            chosen_angle = math.radians(rng.uniform(-48.0, 48.0))

        offset_norm = clamp(chosen_angle / math.radians(64.0), -0.74, 0.74)
        desired_px = x_int - offset_norm * (PADDLE_W / 2.0)

        # If a second ball is arriving soon in this same half, lean paddle toward it while still covering x_int
        if second_x_int is not None:
            lean_dir = 1.0 if second_x_int > x_int else -1.0
            desired_px = x_int + lean_dir * (PADDLE_W * 0.30)

        # Ensure paddle still solidly covers x_int
        cov_lo = x_int - PADDLE_W * 0.38
        cov_hi = x_int + PADDLE_W * 0.38
        desired_px = clamp(desired_px, cov_lo, cov_hi)
        return clamp(desired_px, pad["min_x"], pad["max_x"])

    active_cutoff = max(14.0, target_duration - 2.6)
    hard_cutoff = target_duration - 1.25
    t = 0.0
    last_paddle_sample_t = 0.0
    max_steps = int((target_duration + 3.0) / SIM_DT)
    grid_y1 = GRID_Y0 + ROWS * CELL_PITCH

    for _ in range(max_steps):
        t += SIM_DT

        # 1. Check staggered ball launches
        for b in balls:
            if b["state"] == "WAITING":
                side = b["cfg"]["home_side"]
                b["x"] = paddles[side]["x"] + b["cfg"]["mount_dx"]
                b["y"] = impact_y
                if t >= b["cfg"]["launch_t"]:
                    b["vertices"].append((t, b["x"], b["y"]))
                    b["state"] = "FLYING"
                    paddles[side]["hit_times"].append(t)
                elif t - b["last_mount_sample_t"] >= (1.0 / 20.0):
                    b["vertices"].append((t, b["x"], b["y"]))
                    b["last_mount_sample_t"] = t

        # 2. Advance flying balls & resolve wall + brick collisions
        for b in balls:
            if b["state"] != "FLYING":
                continue

            b["x"] += b["vx"] * SIM_DT
            b["y"] += b["vy"] * SIM_DT
            recorded = False

            # Left / Right walls
            if b["x"] <= min_bx:
                b["x"] = min_bx
                b["vx"] = abs(b["vx"])
                b["vertices"].append((t, b["x"], b["y"]))
                recorded = True
            elif b["x"] >= max_bx:
                b["x"] = max_bx
                b["vx"] = -abs(b["vx"])
                b["vertices"].append((t, b["x"], b["y"]))
                recorded = True

            # Top wall
            if b["y"] <= min_by:
                b["y"] = min_by
                b["vy"] = abs(b["vy"])
                deconflict_downward_ball(b)
                if not recorded:
                    b["vertices"].append((t, b["x"], b["y"]))
                    recorded = True
                for pad in paddles.values():
                    if pad["locked_ball"] == b["idx"]:
                        pad["locked_ball"] = None

            # Brick collisions
            if active and (GRID_Y0 - BALL_R - 2.0) <= b["y"] <= (grid_y1 + BALL_R + 2.0):
                c_lo = max(0, int((b["x"] - BALL_R - grid_x0) // CELL_PITCH) - 1)
                c_hi = min(num_cols - 1, int((b["x"] + BALL_R - grid_x0) // CELL_PITCH) + 1)
                r_lo = max(0, int((b["y"] - BALL_R - GRID_Y0) // CELL_PITCH) - 1)
                r_hi = min(ROWS - 1, int((b["y"] + BALL_R - GRID_Y0) // CELL_PITCH) + 1)

                best_hit = None
                best_dist2 = float("inf")
                for c in range(c_lo, c_hi + 1):
                    for r in range(r_lo, r_hi + 1):
                        if (c, r) not in active:
                            continue
                        rx0, ry0, rx1, ry1 = brick_rect(c, r, grid_x0)
                        qx = clamp(b["x"], rx0, rx1)
                        qy = clamp(b["y"], ry0, ry1)
                        dx = b["x"] - qx
                        dy = b["y"] - qy
                        dist2 = dx * dx + dy * dy
                        if dist2 <= BALL_R * BALL_R and dist2 < best_dist2:
                            best_dist2 = dist2
                            best_hit = (c, r, rx0, ry0, rx1, ry1, dx, dy)

                if best_hit is not None:
                    c, r, rx0, ry0, rx1, ry1, dx, dy = best_hit
                    orig_lvl = active.pop((c, r))
                    brick_hits[(c, r)] = (t, orig_lvl)

                    if abs(dx) > abs(dy):
                        b["vx"] = -b["vx"]
                        b["x"] = (rx1 + BALL_R + 0.1) if dx >= 0 else (rx0 - BALL_R - 0.1)
                    elif abs(dy) > abs(dx):
                        b["vy"] = -b["vy"]
                        b["y"] = (ry1 + BALL_R + 0.1) if dy >= 0 else (ry0 - BALL_R - 0.1)
                    else:
                        cx = (rx0 + rx1) / 2.0
                        cy = (ry0 + ry1) / 2.0
                        if abs(b["x"] - cx) > abs(b["y"] - cy):
                            b["vx"] = abs(b["vx"]) if b["x"] > cx else -abs(b["vx"])
                        else:
                            b["vy"] = abs(b["vy"]) if b["y"] > cy else -abs(b["vy"])

                    b["vx"], b["vy"] = normalize_ball_velocity(b["vx"], b["vy"])
                    b["x"] = clamp(b["x"], min_bx, max_bx)
                    b["y"] = clamp(b["y"], min_by, impact_y)
                    if b["vy"] > 0:
                        deconflict_downward_ball(b)

                    if not recorded:
                        b["vertices"].append((t, b["x"], b["y"]))
                        recorded = True

                    for pad in paddles.values():
                        if pad["locked_ball"] == b["idx"]:
                            pad["locked_ball"] = None

        # 3. Proactive dual-paddle tracking (each paddle defends its own half)
        incoming = {"left": [], "right": []}
        ascending = {"left": [], "right": []}
        for b in balls:
            if b["state"] != "FLYING":
                continue
            if b["vy"] > 0:
                dt_rem, x_int, side = predict_landing(b)
                incoming[side].append((dt_rem, x_int, b))
            else:
                side = "left" if b["x"] <= MID_X else "right"
                ascending[side].append(b)

        for side, pad in paddles.items():
            inc = sorted(incoming[side], key=lambda item: item[0])
            if inc:
                dt1, x_int1, b1 = inc[0]
                second_x = inc[1][1] if (len(inc) > 1 and (inc[1][0] - dt1) < 0.36) else None
                if pad["locked_ball"] != b1["idx"]:
                    pad["aim_px"] = choose_aim_px(side, x_int1, second_x_int=second_x)
                    pad["locked_ball"] = b1["idx"]
                # Ensure target always covers current x_int1 if ball bounced off side wall
                pad["aim_px"] = clamp(
                    pad["aim_px"],
                    max(pad["min_x"], x_int1 - PADDLE_W * 0.40),
                    min(pad["max_x"], x_int1 + PADDLE_W * 0.40),
                )
                diff = pad["aim_px"] - pad["x"]
                req_speed = abs(diff) / max(dt1 - 0.025, 0.010)
                step = clamp(req_speed, 260.0, MAX_PADDLE_SPEED) * SIM_DT
                if abs(diff) <= step:
                    pad["x"] = pad["aim_px"]
                else:
                    pad["x"] += math.copysign(step, diff)
            else:
                pad["locked_ball"] = None
                if ascending[side]:
                    avg_bx = sum(b["x"] for b in ascending[side]) / len(ascending[side])
                    ready_x = clamp(0.55 * avg_bx + 0.45 * pad["home_x"], pad["min_x"], pad["max_x"])
                else:
                    ready_x = pad["home_x"]
                diff = ready_x - pad["x"]
                step = 320.0 * SIM_DT
                if abs(diff) <= step:
                    pad["x"] = ready_x
                else:
                    pad["x"] += math.copysign(step, diff)

            pad["x"] = clamp(pad["x"], pad["min_x"], pad["max_x"])

        # Update any already-caught balls riding on their paddles
        for b in balls:
            if b["state"] == "CAUGHT":
                pad = paddles[b["catch_side"]]
                b["x"] = clamp(pad["x"] + b["catch_dx"], min_bx, max_bx)
                b["y"] = impact_y
                if t - b["last_mount_sample_t"] >= (1.0 / 20.0):
                    b["vertices"].append((t, b["x"], b["y"]))
                    b["last_mount_sample_t"] = t

        # 4. Resolve paddle bounces & end-of-loop catches
        for b in balls:
            if b["state"] == "FLYING" and b["vy"] > 0 and b["y"] >= impact_y:
                b["y"] = impact_y
                side = "left" if b["x"] <= MID_X else "right"
                pad = paddles[side]

                # Smooth physical contact check; if micro-gap from dual-ball save, nudge within smooth budget
                max_reach = PADDLE_W / 2.0 + BALL_R
                if abs(b["x"] - pad["x"]) > max_reach:
                    needed = b["x"] - math.copysign(PADDLE_W * 0.44, b["x"] - pad["x"])
                    pad["x"] = clamp(needed, pad["min_x"], pad["max_x"])

                b["vertices"].append((t, b["x"], b["y"]))
                pad["samples"].append((t, pad["x"]))
                pad["hit_times"].append(t)
                pad["locked_ball"] = None

                if t >= active_cutoff:
                    b["state"] = "CAUGHT"
                    b["catch_side"] = side
                    b["catch_dx"] = clamp(b["x"] - pad["x"], -PADDLE_W * 0.36, PADDLE_W * 0.36)
                    b["last_mount_sample_t"] = t
                    continue

                hit_offset = clamp((b["x"] - pad["x"]) / (PADDLE_W / 2.0), -0.82, 0.82)
                bounce_angle = hit_offset * math.radians(64.0)
                b["vx"] = BALL_SPEED * math.sin(bounce_angle)
                b["vy"] = -BALL_SPEED * math.cos(bounce_angle)
                if abs(b["vx"]) < 0.15 * BALL_SPEED:
                    b["vx"] = math.copysign(0.17 * BALL_SPEED, rng.choice([-1.0, 1.0]))
                    b["vy"] = -math.sqrt(max(BALL_SPEED * BALL_SPEED - b["vx"] * b["vx"], 1.0))

        # Record 20Hz smooth paddle samples
        if t - last_paddle_sample_t >= (1.0 / 20.0):
            paddles["left"]["samples"].append((t, paddles["left"]["x"]))
            paddles["right"]["samples"].append((t, paddles["right"]["x"]))
            last_paddle_sample_t = t

        # Finish active phase once all 3 balls are caught (or hard_cutoff reached)
        if all(b["state"] == "CAUGHT" for b in balls) or t >= hard_cutoff:
            for b in balls:
                if b["state"] != "CAUGHT":
                    b["vertices"].append((t, b["x"], b["y"]))
                    b["state"] = "CAUGHT"
            paddles["left"]["samples"].append((t, paddles["left"]["x"]))
            paddles["right"]["samples"].append((t, paddles["right"]["x"]))
            catch_t = t
            break
    else:
        catch_t = t

    # Seamless loop reset: glide both paddles & all 3 balls smoothly back to exact t=0 launch positions
    glide_dur = 1.15
    total_duration = round(catch_t + glide_dur, 2)
    start_lpx = paddles["left"]["x"]
    start_rpx = paddles["right"]["x"]
    ball_catch_pos = [(b["x"], b["y"]) for b in balls]

    glide_steps = 16
    for step_i in range(1, glide_steps + 1):
        u = step_i / glide_steps
        ease = u * u * (3.0 - 2.0 * u)
        gt = catch_t + u * (total_duration - catch_t)

        lpx = start_lpx + (LEFT_HOME_X - start_lpx) * ease
        rpx = start_rpx + (RIGHT_HOME_X - start_rpx) * ease
        paddles["left"]["samples"].append((gt, lpx))
        paddles["right"]["samples"].append((gt, rpx))

        for b_idx, b in enumerate(balls):
            cfg = b["cfg"]
            target_bx = (LEFT_HOME_X if cfg["home_side"] == "left" else RIGHT_HOME_X) + cfg["mount_dx"]
            target_by = impact_y
            cx0, cy0 = ball_catch_pos[b_idx]
            gbx = cx0 + (target_bx - cx0) * ease
            gby = cy0 + (target_by - cy0) * ease
            b["vertices"].append((gt, gbx, gby))

    return {
        "duration": total_duration,
        "catch_t": catch_t,
        "balls": balls,
        "paddles": paddles,
        "brick_hits": brick_hits,
    }


def eval_piecewise_linear(samples, query_t: float):
    """Evaluate (t, x, y) piecewise linear trajectory at query_t."""
    if query_t <= samples[0][0]:
        return samples[0][1], samples[0][2]
    if query_t >= samples[-1][0]:
        return samples[-1][1], samples[-1][2]

    lo = 0
    hi = len(samples) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if samples[mid][0] <= query_t:
            lo = mid
        else:
            hi = mid

    t0, x0, y0 = samples[lo]
    t1, x1, y1 = samples[hi]
    if t1 <= t0:
        return x1, y1
    alpha = (query_t - t0) / (t1 - t0)
    return x0 + (x1 - x0) * alpha, y0 + (y1 - y0) * alpha


def build_lagged_trail(ball_vertices, lag: float, duration: float):
    """Build exact corner-preserving lagged ball trail keyframes."""
    times = {0.0, duration}
    for (tv, _, _) in ball_vertices:
        times.add(tv)
        shifted = tv + lag
        if 0.0 < shifted < duration:
            times.add(shifted)
    sorted_times = sorted(times)
    result = []
    for qt in sorted_times:
        src_t = max(0.0, qt - lag)
        x, y = eval_piecewise_linear(ball_vertices, src_t)
        result.append((qt, x, y))
    return result


def format_smil_series(points, duration: float, value_fn):
    """Format strictly-increasing normalized keyTimes (5dp) and rounded values (1dp)."""
    cleaned = []
    last_kt = -1.0
    for pt in points:
        t = pt[0]
        kt = clamp(t / duration, 0.0, 1.0)
        kt_rounded = round(kt, 5)
        if cleaned and kt_rounded <= last_kt:
            if kt_rounded >= 1.0:
                cleaned[-1] = (1.0, value_fn(pt))
            continue
        cleaned.append((kt_rounded, value_fn(pt)))
        last_kt = kt_rounded

    if not cleaned:
        return "0;1", "0;0"

    if cleaned[0][0] != 0.0:
        cleaned.insert(0, (0.0, cleaned[0][1]))
    if cleaned[-1][0] != 1.0:
        cleaned.append((1.0, cleaned[-1][1]))

    key_times = ";".join(
        f"{kt:.5f}".rstrip("0").rstrip(".") if kt not in (0.0, 1.0) else ("0" if kt == 0.0 else "1")
        for kt, _ in cleaned
    )
    values = ";".join(val for _, val in cleaned)
    return key_times, values


def build_brick_fill_anim(orig_color: str, hit_t: float, col: int, num_cols: int, catch_t: float, duration: float) -> str:
    """Build compact SMIL fill animation: flash white -> clear to empty -> wave-regenerate."""
    empty_color = LEVEL_COLORS[0]
    flash_color = "#f0f6fc"

    t_flash = min(hit_t + 0.035, catch_t - 0.10)
    t_clear = min(hit_t + 0.15, catch_t - 0.03)

    wave_frac = col / max(num_cols - 1, 1)
    regen_span = max(duration - catch_t, 0.6)
    t_regen_start = catch_t + 0.08 + wave_frac * (regen_span * 0.50)
    t_regen_end = min(t_regen_start + 0.34, duration - 0.03)

    keyframes = [
        (0.0, orig_color),
        (max(0.002, hit_t), orig_color),
        (t_flash, flash_color),
        (t_clear, empty_color),
        (max(t_clear + 0.02, t_regen_start), empty_color),
        (t_regen_end, orig_color),
        (duration, orig_color),
    ]

    kts = []
    vals = []
    prev_kt = -1.0
    for kt_sec, color in keyframes:
        kt = round(clamp(kt_sec / duration, 0.0, 1.0), 5)
        if kt <= prev_kt:
            kt = round(min(1.0, prev_kt + 0.0002), 5)
            if kt <= prev_kt:
                continue
        kts.append(kt)
        vals.append(color)
        prev_kt = kt

    if kts[-1] < 1.0:
        kts.append(1.0)
        vals.append(orig_color)
    else:
        vals[-1] = orig_color

    kt_str = ";".join("0" if k == 0.0 else ("1" if k == 1.0 else f"{k:.5f}".rstrip("0").rstrip(".")) for k in kts)
    val_str = ";".join(vals)
    return (
        f'<animate attributeName="fill" values="{val_str}" '
        f'keyTimes="{kt_str}" dur="{duration:.2f}s" repeatCount="indefinite"/>'
    )


def build_paddle_pulse_anim(hit_times, duration: float) -> str:
    """Build subtle specular flash on a paddle's top highlight on each ball bounce."""
    if not hit_times:
        return ""
    keyframes = [(0.0, 0.45)]
    for ht in sorted(hit_times):
        t0 = max(0.004, ht - 0.01)
        t1 = min(duration - 0.02, ht + 0.02)
        t2 = min(duration - 0.01, ht + 0.14)
        keyframes.append((t0, 0.45))
        keyframes.append((t1, 1.0))
        keyframes.append((t2, 0.45))
    keyframes.append((duration, 0.45))

    kts = []
    vals = []
    prev_kt = -1.0
    for ts, op in keyframes:
        kt = round(clamp(ts / duration, 0.0, 1.0), 5)
        if kt <= prev_kt:
            continue
        kts.append(kt)
        vals.append(f"{op:.2f}".rstrip("0").rstrip("."))
        prev_kt = kt

    if kts[-1] < 1.0:
        kts.append(1.0)
        vals.append("0.45")

    kt_str = ";".join("0" if k == 0.0 else ("1" if k == 1.0 else f"{k:.5f}".rstrip("0").rstrip(".")) for k in kts)
    val_str = ";".join(vals)
    return (
        f'<animate attributeName="opacity" values="{val_str}" '
        f'keyTimes="{kt_str}" dur="{duration:.2f}s" repeatCount="indefinite"/>'
    )


def render_graphic(grid, month_labels, total_contributions: int, sim_result, grid_x0: float) -> str:
    """Assemble clean, lightweight, GitHub-safe animated markup."""
    duration = sim_result["duration"]
    catch_t = sim_result["catch_t"]
    balls = sim_result["balls"]
    paddles = sim_result["paddles"]
    brick_hits = sim_result["brick_hits"]
    num_cols = len(grid)

    # Render dual paddles
    paddle_specs = [
        ("left", "url(#paddleLeftGrad)", "#bbf7d0"),
        ("right", "url(#paddleRightGrad)", "#ddd6fe"),
    ]
    paddle_elements = []
    for side, grad_fill, hi_color in paddle_specs:
        pad = paddles[side]
        samples = pad["samples"]
        p_kt, p_x_vals = format_smil_series(samples, duration, lambda p: f"{(p[1] - PADDLE_W / 2.0):.1f}")
        ph_kt, ph_x_vals = format_smil_series(samples, duration, lambda p: f"{(p[1] - PADDLE_W / 2.0 + 6.0):.1f}")
        px0 = samples[0][1] - PADDLE_W / 2.0
        pulse_anim = build_paddle_pulse_anim(pad["hit_times"], duration)
        paddle_elements.extend([
            f'      <rect x="{px0:.1f}" y="{PADDLE_Y:.1f}" width="{PADDLE_W:.0f}" height="{PADDLE_H:.0f}" rx="4" fill="{grad_fill}" filter="url(#paddleGlow)">',
            f'        <animate attributeName="x" values="{p_x_vals}" keyTimes="{p_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
            '      </rect>',
            f'      <rect x="{px0 + 6.0:.1f}" y="{PADDLE_Y + 1.2:.1f}" width="{PADDLE_W - 12.0:.0f}" height="2" rx="1" fill="{hi_color}" opacity="0.52">',
            f'        <animate attributeName="x" values="{ph_x_vals}" keyTimes="{ph_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
            f'        {pulse_anim}',
            '      </rect>',
        ])

    # Render 3 balls + crisp neon motion trails
    trail_elements = []
    ball_elements = []
    trail_lags = [(0.020, 3.6, 0.40), (0.042, 2.5, 0.20)]

    for b in balls:
        cfg = b["cfg"]
        verts = b["vertices"]
        b_kt, bx_vals = format_smil_series(verts, duration, lambda p: f"{p[1]:.1f}")
        _, by_vals = format_smil_series(verts, duration, lambda p: f"{p[2]:.1f}")
        bx0, by0 = verts[0][1], verts[0][2]

        for lag, tr, op in trail_lags:
            lagged = build_lagged_trail(verts, lag, duration)
            t_kt, tx_vals = format_smil_series(lagged, duration, lambda p: f"{p[1]:.1f}")
            _, ty_vals = format_smil_series(lagged, duration, lambda p: f"{p[2]:.1f}")
            tx0, ty0 = lagged[0][1], lagged[0][2]
            trail_elements.append(
                f'      <circle cx="{tx0:.1f}" cy="{ty0:.1f}" r="{tr:.1f}" fill="{cfg["trail"]}" opacity="{op:.2f}">'
                f'<animate attributeName="cx" values="{tx_vals}" keyTimes="{t_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>'
                f'<animate attributeName="cy" values="{ty_vals}" keyTimes="{t_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>'
                f'</circle>'
            )

        ball_elements.extend([
            f'      <circle cx="{bx0:.1f}" cy="{by0:.1f}" r="{BALL_R:.1f}" fill="url(#{cfg["grad_id"]})" stroke="{cfg["rim"]}" stroke-width="1.1" filter="url(#ballGlow)">',
            f'        <animate attributeName="cx" values="{bx_vals}" keyTimes="{b_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
            f'        <animate attributeName="cy" values="{by_vals}" keyTimes="{b_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
            '      </circle>',
        ])

    # Month labels
    month_svg = []
    for c, label in month_labels:
        mx = grid_x0 + c * CELL_PITCH
        month_svg.append(f'  <text x="{mx:.1f}" y="49" class="axis-label">{label}</text>')

    # Weekday labels (Mon-Sun rows: 0=Mon, 2=Wed, 4=Fri, 6=Sun)
    day_svg = []
    for r, label in [(0, "Mon"), (2, "Wed"), (4, "Fri"), (6, "Sun")]:
        dy = GRID_Y0 + r * CELL_PITCH + 9.5
        day_svg.append(f'  <text x="42" y="{dy:.1f}" text-anchor="end" class="axis-label">{label}</text>')

    # Contribution brick tiles
    brick_svg = []
    for c in range(num_cols):
        for r in range(ROWS):
            lvl = grid[c][r]
            x = grid_x0 + c * CELL_PITCH
            y = GRID_Y0 + r * CELL_PITCH
            color = LEVEL_COLORS[lvl]
            stroke_attr = ' stroke="#1b222c" stroke-width="0.6"' if lvl == 0 else ' stroke="#ffffff" stroke-opacity="0.06" stroke-width="0.5"'
            if (c, r) in brick_hits:
                hit_t, orig_lvl = brick_hits[(c, r)]
                anim = build_brick_fill_anim(LEVEL_COLORS[orig_lvl], hit_t, c, num_cols, catch_t, duration)
                brick_svg.append(
                    f'        <rect x="{x:.1f}" y="{y:.1f}" width="{CELL_SIZE:.0f}" height="{CELL_SIZE:.0f}" rx="2.5" fill="{color}"{stroke_attr}>{anim}</rect>'
                )
            else:
                brick_svg.append(
                    f'        <rect x="{x:.1f}" y="{y:.1f}" width="{CELL_SIZE:.0f}" height="{CELL_SIZE:.0f}" rx="2.5" fill="{color}"{stroke_attr}/>'
                )

    # Intensity legend (top right)
    legend_x0 = 758.0
    legend_squares = []
    for idx in range(5):
        lx = legend_x0 + idx * 14.0
        legend_squares.append(
            f'  <rect x="{lx:.1f}" y="17" width="10" height="10" rx="2" fill="{LEVEL_COLORS[idx]}" stroke="#30363d" stroke-width="0.6"/>'
        )

    contrib_label = f"{total_contributions:,} contributions in the last year"

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {CANVAS_W:.0f} {CANVAS_H:.0f}" role="img" aria-label="Contribution Breakout activity chart">',
        '  <defs>',
        '    <pattern id="arenaGrid" width="24" height="24" patternUnits="userSpaceOnUse">',
        '      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#161b22" stroke-width="0.7"/>',
        '    </pattern>',
        '    <linearGradient id="paddleLeftGrad" x1="0%" y1="0%" x2="100%" y2="0%">',
        '      <stop offset="0%" stop-color="#26a641"/>',
        '      <stop offset="55%" stop-color="#39d353"/>',
        '      <stop offset="100%" stop-color="#58a6ff"/>',
        '    </linearGradient>',
        '    <linearGradient id="paddleRightGrad" x1="0%" y1="0%" x2="100%" y2="0%">',
        '      <stop offset="0%" stop-color="#58a6ff"/>',
        '      <stop offset="55%" stop-color="#79c0ff"/>',
        '      <stop offset="100%" stop-color="#a371f7"/>',
        '    </linearGradient>',
        '    <linearGradient id="topAccent" x1="0%" y1="0%" x2="100%" y2="0%">',
        '      <stop offset="0%" stop-color="#30363d" stop-opacity="0"/>',
        '      <stop offset="22%" stop-color="#39d353" stop-opacity="0.75"/>',
        '      <stop offset="50%" stop-color="#58a6ff" stop-opacity="0.9"/>',
        '      <stop offset="78%" stop-color="#a371f7" stop-opacity="0.75"/>',
        '      <stop offset="100%" stop-color="#30363d" stop-opacity="0"/>',
        '    </linearGradient>',
        '    <radialGradient id="ballEmerald" cx="35%" cy="35%" r="65%">',
        '      <stop offset="0%" stop-color="#ffffff"/>',
        '      <stop offset="55%" stop-color="#dcffe4"/>',
        '      <stop offset="100%" stop-color="#39d353"/>',
        '    </radialGradient>',
        '    <radialGradient id="ballCyan" cx="35%" cy="35%" r="65%">',
        '      <stop offset="0%" stop-color="#ffffff"/>',
        '      <stop offset="55%" stop-color="#dbeafe"/>',
        '      <stop offset="100%" stop-color="#58a6ff"/>',
        '    </radialGradient>',
        '    <radialGradient id="ballViolet" cx="35%" cy="35%" r="65%">',
        '      <stop offset="0%" stop-color="#ffffff"/>',
        '      <stop offset="55%" stop-color="#f3e8ff"/>',
        '      <stop offset="100%" stop-color="#a371f7"/>',
        '    </radialGradient>',
        '    <filter id="paddleGlow" x="-30%" y="-120%" width="160%" height="340%">',
        '      <feGaussianBlur stdDeviation="3.0" result="blur"/>',
        '      <feMerge>',
        '        <feMergeNode in="blur"/>',
        '        <feMergeNode in="SourceGraphic"/>',
        '      </feMerge>',
        '    </filter>',
        '    <filter id="ballGlow" x="-120%" y="-120%" width="340%" height="340%">',
        '      <feGaussianBlur stdDeviation="2.3" result="blur"/>',
        '      <feMerge>',
        '        <feMergeNode in="blur"/>',
        '        <feMergeNode in="SourceGraphic"/>',
        '      </feMerge>',
        '    </filter>',
        '    <clipPath id="cardClip">',
        f'      <rect x="1" y="1" width="{CANVAS_W - 2:.0f}" height="{CANVAS_H - 2:.0f}" rx="12"/>',
        '    </clipPath>',
        '    <clipPath id="arenaClip">',
        f'      <rect x="{ARENA_X0:.0f}" y="{ARENA_Y0:.0f}" width="{ARENA_X1 - ARENA_X0:.0f}" height="{ARENA_Y1 - ARENA_Y0:.0f}" rx="8"/>',
        '    </clipPath>',
        '  </defs>',
        '  <style>',
        '    .header-text {',
        '      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;',
        '      font-size: 12px;',
        '      font-weight: 500;',
        f'      fill: {TEXT_PRIMARY};',
        '    }',
        '    .axis-label {',
        '      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;',
        '      font-size: 10px;',
        '      font-weight: 400;',
        f'      fill: {TEXT_MUTED};',
        '    }',
        '    .legend-label {',
        '      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;',
        '      font-size: 10px;',
        f'      fill: {TEXT_MUTED};',
        '    }',
        '  </style>',
        '  <g clip-path="url(#cardClip)">',
        f'    <rect width="{CANVAS_W:.0f}" height="{CANVAS_H:.0f}" fill="{BG_COLOR}"/>',
        f'    <rect x="0" y="0" width="{CANVAS_W:.0f}" height="2" fill="url(#topAccent)"/>',
        '    <!-- Header status & legend -->',
        '    <circle cx="28" cy="22" r="3" fill="#39d353">',
        '      <animate attributeName="opacity" values="0.45;1;0.45" dur="2.6s" repeatCount="indefinite"/>',
        '    </circle>',
        f'    <text x="39" y="26" class="header-text">{contrib_label}</text>',
        '    <text x="748" y="25.5" text-anchor="end" class="legend-label">Less</text>',
        *legend_squares,
        '    <text x="836" y="25.5" class="legend-label">More</text>',
        '    <!-- Month & weekday axes -->',
        *month_svg,
        *day_svg,
        '    <!-- Recessed dark playfield -->',
        '    <g clip-path="url(#arenaClip)">',
        f'      <rect x="{ARENA_X0:.0f}" y="{ARENA_Y0:.0f}" width="{ARENA_X1 - ARENA_X0:.0f}" height="{ARENA_Y1 - ARENA_Y0:.0f}" fill="{ARENA_BG}"/>',
        f'      <rect x="{ARENA_X0:.0f}" y="{ARENA_Y0:.0f}" width="{ARENA_X1 - ARENA_X0:.0f}" height="{ARENA_Y1 - ARENA_Y0:.0f}" fill="url(#arenaGrid)" opacity="0.55"/>',
        f'      <line x1="{MID_X:.0f}" y1="{PADDLE_Y - 10:.0f}" x2="{MID_X:.0f}" y2="{ARENA_Y1 - 4:.0f}" stroke="#21262d" stroke-width="1" stroke-dasharray="2 3"/>',
        '      <!-- Contribution brick field -->',
        '      <g>',
        *brick_svg,
        '      </g>',
        '      <!-- Dual defender paddles -->',
        *paddle_elements,
        '      <!-- Multi-ball neon trails -->',
        *trail_elements,
        '      <!-- 3 fast arcade balls -->',
        *ball_elements,
        '    </g>',
        f'    <rect x="{ARENA_X0:.0f}" y="{ARENA_Y0:.0f}" width="{ARENA_X1 - ARENA_X0:.0f}" height="{ARENA_Y1 - ARENA_Y0:.0f}" rx="8" fill="none" stroke="{SUBTLE_BORDER}" stroke-width="1.2"/>',
        '    <!-- Subtle corner accents -->',
        f'    <path d="M {ARENA_X0:.0f} {ARENA_Y0 + 10:.0f} V {ARENA_Y0 + 8:.0f} Q {ARENA_X0:.0f} {ARENA_Y0:.0f} {ARENA_X0 + 8:.0f} {ARENA_Y0:.0f} H {ARENA_X0 + 14:.0f}" fill="none" stroke="#39d353" stroke-opacity="0.55" stroke-width="1.2"/>',
        f'    <path d="M {ARENA_X1 - 14:.0f} {ARENA_Y1:.0f} H {ARENA_X1 - 8:.0f} Q {ARENA_X1:.0f} {ARENA_Y1:.0f} {ARENA_X1:.0f} {ARENA_Y1 - 8:.0f} V {ARENA_Y1 - 10:.0f}" fill="none" stroke="#a371f7" stroke-opacity="0.55" stroke-width="1.2"/>',
        '  </g>',
        f'  <rect x="1" y="1" width="{CANVAS_W - 2:.0f}" height="{CANVAS_H - 2:.0f}" rx="12" fill="none" stroke="{BORDER_COLOR}" stroke-width="1.2"/>',
        '</svg>',
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Generate Contribution Breakout graphic.")
    parser.add_argument("--username", default="mohammad30395", help="GitHub username.")
    parser.add_argument("--output", default="assets/contribution-breakout.svg", help="Output path.")
    parser.add_argument("--mock", action="store_true", help="Use realistic deterministic mock contribution data.")
    parser.add_argument("--duration", type=float, default=18.5, help="Target loop duration in seconds (16-20).")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic random seed.")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if args.mock or not token:
        source = "mock (requested)" if args.mock else "mock (GITHUB_TOKEN not set)"
        grid, month_labels, total_contributions = generate_mock_contributions(seed=args.seed)
    else:
        source = f"GitHub GraphQL ({args.username})"
        try:
            grid, month_labels, total_contributions = fetch_github_contributions(args.username, token)
        except (urllib.error.URLError, RuntimeError, KeyError, json.JSONDecodeError) as exc:
            print(f"Error fetching GitHub contributions: {exc}", file=sys.stderr)
            sys.exit(1)

    num_cols = len(grid)
    grid_w = num_cols * CELL_PITCH - CELL_GAP
    grid_x0 = ARENA_X0 + (ARENA_X1 - ARENA_X0 - grid_w) / 2.0

    sim = simulate_breakout(grid, grid_x0=grid_x0, target_duration=args.duration, seed=args.seed)
    content = render_graphic(grid, month_labels, total_contributions, sim, grid_x0=grid_x0)

    out_dir = os.path.dirname(os.path.abspath(args.output))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as fh:
        fh.write(content)

    active_total = sum(1 for col in grid for lvl in col if lvl > 0)
    cleared = len(sim["brick_hits"])
    size_kb = os.path.getsize(args.output) / 1024.0
    all_bx = [p[1] for b in sim["balls"] for p in b["vertices"]]
    all_by = [p[2] for b in sim["balls"] for p in b["vertices"]]
    l_px = [p[1] for p in sim["paddles"]["left"]["samples"]]
    r_px = [p[1] for p in sim["paddles"]["right"]["samples"]]
    total_rallies = len(sim["paddles"]["left"]["hit_times"]) + len(sim["paddles"]["right"]["hit_times"])

    print(f"Source:          {source}")
    print(f"Grid:            {num_cols} weeks x {ROWS} days ({active_total} active bricks, {total_contributions} contributions)")
    print(f"Simulation:      {sim['duration']:.2f}s loop | 3 balls | {cleared} bricks cleared | {total_rallies} dual-paddle rallies")
    print(f"Ball bounds:     x=[{min(all_bx):.1f}, {max(all_bx):.1f}] (arena {ARENA_X0:.0f}..{ARENA_X1:.0f}), y=[{min(all_by):.1f}, {max(all_by):.1f}] (arena {ARENA_Y0:.0f}..{ARENA_Y1:.0f})")
    print(f"Left paddle:     edges=[{min(l_px) - PADDLE_W / 2:.1f}, {max(l_px) + PADDLE_W / 2:.1f}]")
    print(f"Right paddle:    edges=[{min(r_px) - PADDLE_W / 2:.1f}, {max(r_px) + PADDLE_W / 2:.1f}]")
    print(f"Min separation:  {(min(r_px) - PADDLE_W / 2) - (max(l_px) + PADDLE_W / 2):.1f}px")
    print(f"Output:          {args.output} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
