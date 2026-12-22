#!/usr/bin/env python3
"""Generate an animated GitHub-dark-mode Contribution Breakout graphic."""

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

MAX_COLS = 53
ROWS = 7
CELL_SIZE = 12.0
CELL_GAP = 3.0
CELL_PITCH = CELL_SIZE + CELL_GAP

GRID_X0 = 58.0
GRID_Y0 = 74.0  # 16px upper corridor above row 0 so the ball can break through

PADDLE_W = 88.0
PADDLE_H = 8.0
PADDLE_Y = 278.0
PADDLE_MARGIN = 4.0

BALL_R = 4.5
BALL_SPEED = 315.0
SIM_DT = 1.0 / 120.0

# GitHub Dark Default palette
BG_COLOR = "#0d1117"
ARENA_BG = "#0a0e14"
BORDER_COLOR = "#30363d"
SUBTLE_BORDER = "#21262d"
TEXT_PRIMARY = "#e6edf3"
TEXT_MUTED = "#8b949e"
PADDLE_COLOR = "#58a6ff"
PADDLE_HIGHLIGHT = "#bae6fd"
BALL_CORE = "#f0f6fc"
BALL_RIM = "#39d353"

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
    # End on today; span 53 Mon-Sun weeks ending on the week containing today
    end_sunday = today + datetime.timedelta(days=(6 - today.weekday()))
    start_monday = end_sunday - datetime.timedelta(days=MAX_COLS * 7 - 1)

    # Create several realistic sprint / hackathon bursts across the year
    burst_centers = [6, 14, 21, 31, 39, 46, 50]

    raw_days = []
    total = 0
    for day_offset in range(MAX_COLS * 7):
        d = start_monday + datetime.timedelta(days=day_offset)
        if d > today:
            continue

        week_idx = day_offset // 7
        dow = d.weekday()  # 0=Mon .. 6=Sun

        # Base activity probability higher on weekdays and during sprint clusters
        in_burst = any(abs(week_idx - bc) <= 1 for bc in burst_centers)
        base_prob = 0.54 if dow < 5 else 0.36
        if in_burst:
            base_prob += 0.24
        if week_idx >= MAX_COLS - 6:
            base_prob += 0.14  # Active recent streak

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

    # Anchor on the Monday of the week containing max_date, working back MAX_COLS weeks
    end_monday = max_date - datetime.timedelta(days=max_date.weekday())
    start_monday = end_monday - datetime.timedelta(days=(MAX_COLS - 1) * 7)

    # If the calendar fits in fewer than MAX_COLS weeks, still align cleanly to the actual start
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
        r = d.weekday()  # 0 = Mon .. 6 = Sun
        if 0 <= c < num_cols and 0 <= r < ROWS:
            grid[c][r] = lvl
            col_dates[c].append(d)

    # Derive crisp non-overlapping month labels (Jan-Dec)
    month_labels = []
    last_month = None
    last_col = -99
    for c in range(num_cols):
        dates = col_dates[c]
        if not dates:
            continue
        # Prefer the month of a day that is the 1st of the month in this column
        first_of_month = [d for d in dates if d.day == 1]
        if first_of_month:
            m = first_of_month[0].month
        elif c == 0:
            m = dates[0].month
        else:
            continue

        if m != last_month:
            if c - last_col < 3 and month_labels:
                # Avoid cramped label right at column 0 when next month starts in col 1-2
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


def simulate_breakout(grid, grid_x0: float, target_duration: float = 22.0, seed: int = 42):
    """Run deterministic fixed-timestep Breakout simulation with smart paddle tracking."""
    rng = random.Random(seed)
    num_cols = len(grid)

    # Track active bricks (level > 0)
    active = {}
    for c in range(num_cols):
        for r in range(ROWS):
            if grid[c][r] > 0:
                active[(c, r)] = grid[c][r]

    min_bx = ARENA_X0 + BALL_R + 1.0
    max_bx = ARENA_X1 - BALL_R - 1.0
    min_by = ARENA_Y0 + BALL_R + 1.0
    paddle_min_x = ARENA_X0 + PADDLE_W / 2.0 + PADDLE_MARGIN
    paddle_max_x = ARENA_X1 - PADDLE_W / 2.0 - PADDLE_MARGIN

    # Start centered horizontally at the paddle
    start_x = (ARENA_X0 + ARENA_X1) / 2.0
    bx = start_x
    by = PADDLE_Y - BALL_R
    paddle_x = start_x

    # Launch upward at a lively angle aimed toward the active field
    launch_angle = math.radians(-26.0)
    vx = BALL_SPEED * math.sin(launch_angle)
    vy = -BALL_SPEED * math.cos(launch_angle)

    # Recording buffers
    ball_vertices = [(0.0, bx, by)]
    paddle_samples = [(0.0, paddle_x)]
    paddle_hit_times = []
    brick_hits = {}  # (c, r) -> (hit_time, original_level)

    # Aiming state for descending rallies
    aim_target_paddle_x = start_x
    aim_locked = False
    rally_index = 0
    zone_order = [0.12, 0.86, 0.34, 0.70, 0.06, 0.94, 0.50, 0.22, 0.78]

    def choose_paddle_target(curr_bx, curr_by, curr_vx, curr_vy):
        nonlocal rally_index
        dt_fall = max((PADDLE_Y - BALL_R - curr_by) / max(curr_vy, 1e-4), 0.01)
        x_int = reflect_in_bounds(curr_bx + curr_vx * dt_fall, min_bx, max_bx)

        if active:
            # Sweep across left/mid/right zones so the rally clears bricks across the full year
            preferred_frac = zone_order[rally_index % len(zone_order)]
            rally_index += 1
            preferred_x = ARENA_X0 + preferred_frac * (ARENA_X1 - ARENA_X0)

            # Pick from exposed bricks near the preferred zone, allowing single wall-bank shots too
            candidates = []
            max_aim_rad = math.radians(63.0)
            for (c, r) in active:
                rx0, ry0, rx1, ry1 = brick_rect(c, r, grid_x0)
                cx = (rx0 + rx1) / 2.0
                cy = (ry0 + ry1) / 2.0
                dy = max((PADDLE_Y - BALL_R) - cy, 1.0)
                angle = math.atan2(cx - x_int, dy)
                if abs(angle) <= max_aim_rad:
                    exposed_bonus = 0.0 if (c, r + 1) not in active else 32.0
                    score = abs(cx - preferred_x) + exposed_bonus + rng.uniform(-12.0, 12.0)
                    candidates.append((score, angle, cx))

            if candidates:
                candidates.sort(key=lambda item: item[0])
                chosen_angle = candidates[0][1]
            else:
                (c, r) = min(active.keys(), key=lambda cr: abs((grid_x0 + cr[0] * CELL_PITCH) - preferred_x))
                cx = grid_x0 + c * CELL_PITCH + CELL_SIZE / 2.0
                cy = GRID_Y0 + r * CELL_PITCH + CELL_SIZE / 2.0
                chosen_angle = clamp(
                    math.atan2(cx - x_int, max((PADDLE_Y - BALL_R) - cy, 1.0)),
                    -max_aim_rad,
                    max_aim_rad,
                )
        else:
            chosen_angle = math.radians(rng.uniform(-48.0, 48.0))

        # Translate desired launch angle into paddle hit offset
        max_bounce_rad = math.radians(64.0)
        offset_norm = clamp(chosen_angle / max_bounce_rad, -0.78, 0.78)
        desired_px = clamp(x_int - offset_norm * (PADDLE_W / 2.0), paddle_min_x, paddle_max_x)
        return desired_px, x_int

    active_cutoff = max(16.0, target_duration - 2.3)
    hard_cutoff = target_duration - 1.1
    t = 0.0
    last_paddle_sample_t = 0.0
    caught = False
    catch_t = 0.0
    max_steps = int((target_duration + 4.0) / SIM_DT)

    for _ in range(max_steps):
        t += SIM_DT
        bx += vx * SIM_DT
        by += vy * SIM_DT

        vertex_recorded = False

        # Left / Right wall bounce
        if bx <= min_bx:
            bx = min_bx
            vx = abs(vx)
            ball_vertices.append((t, bx, by))
            vertex_recorded = True
        elif bx >= max_bx:
            bx = max_bx
            vx = -abs(vx)
            ball_vertices.append((t, bx, by))
            vertex_recorded = True

        # Top wall bounce
        if by <= min_by:
            by = min_by
            vy = abs(vy)
            if not vertex_recorded:
                ball_vertices.append((t, bx, by))
                vertex_recorded = True

        # Brick collision check (only when ball is in the brick band)
        grid_y1 = GRID_Y0 + ROWS * CELL_PITCH
        if active and (GRID_Y0 - BALL_R - 2.0) <= by <= (grid_y1 + BALL_R + 2.0):
            # Restrict search to nearby cells
            c_lo = max(0, int((bx - BALL_R - grid_x0) // CELL_PITCH) - 1)
            c_hi = min(num_cols - 1, int((bx + BALL_R - grid_x0) // CELL_PITCH) + 1)
            r_lo = max(0, int((by - BALL_R - GRID_Y0) // CELL_PITCH) - 1)
            r_hi = min(ROWS - 1, int((by + BALL_R - GRID_Y0) // CELL_PITCH) + 1)

            best_hit = None
            best_dist2 = float("inf")
            for c in range(c_lo, c_hi + 1):
                for r in range(r_lo, r_hi + 1):
                    if (c, r) not in active:
                        continue
                    rx0, ry0, rx1, ry1 = brick_rect(c, r, grid_x0)
                    qx = clamp(bx, rx0, rx1)
                    qy = clamp(by, ry0, ry1)
                    dx = bx - qx
                    dy = by - qy
                    dist2 = dx * dx + dy * dy
                    if dist2 <= BALL_R * BALL_R and dist2 < best_dist2:
                        best_dist2 = dist2
                        best_hit = (c, r, rx0, ry0, rx1, ry1, dx, dy)

            if best_hit is not None:
                c, r, rx0, ry0, rx1, ry1, dx, dy = best_hit
                orig_lvl = active.pop((c, r))
                brick_hits[(c, r)] = (t, orig_lvl)

                # Resolve axis of reflection cleanly
                if abs(dx) > abs(dy):
                    vx = -vx
                    if dx >= 0:
                        bx = rx1 + BALL_R + 0.1
                    else:
                        bx = rx0 - BALL_R - 0.1
                elif abs(dy) > abs(dx):
                    vy = -vy
                    if dy >= 0:
                        by = ry1 + BALL_R + 0.1
                    else:
                        by = ry0 - BALL_R - 0.1
                else:
                    # Corner hit: push along dominant incoming axis
                    cx = (rx0 + rx1) / 2.0
                    cy = (ry0 + ry1) / 2.0
                    if abs(bx - cx) > abs(by - cy):
                        vx = abs(vx) if bx > cx else -abs(vx)
                    else:
                        vy = abs(vy) if by > cy else -abs(vy)

                # Enforce constant speed & anti-stall vertical/horizontal minimums
                min_vy = 0.36 * BALL_SPEED
                min_vx = 0.12 * BALL_SPEED
                if abs(vy) < min_vy:
                    vy = math.copysign(min_vy, vy if vy != 0 else 1.0)
                if abs(vx) < min_vx:
                    vx = math.copysign(min_vx, vx if vx != 0 else 1.0)
                mag = math.hypot(vx, vy)
                vx = vx / mag * BALL_SPEED
                vy = vy / mag * BALL_SPEED

                bx = clamp(bx, min_bx, max_bx)
                by = clamp(by, min_by, PADDLE_Y - BALL_R)

                if not vertex_recorded:
                    ball_vertices.append((t, bx, by))
                    vertex_recorded = True

                # Re-evaluate descending paddle intercept whenever trajectory changes
                aim_locked = False

        # Smooth paddle tracking logic
        if vy > 0:
            if not aim_locked:
                aim_target_paddle_x, _ = choose_paddle_target(bx, by, vx, vy)
                aim_locked = True
            dt_rem = max((PADDLE_Y - BALL_R - by) / max(vy, 1e-4), SIM_DT)
            diff = aim_target_paddle_x - paddle_x
            # Move smoothly to arrive slightly before ball impact
            desired_speed = abs(diff) / max(dt_rem - 0.05, 0.015)
            max_step = clamp(desired_speed, 160.0, 950.0) * SIM_DT
            if abs(diff) <= max_step:
                paddle_x = aim_target_paddle_x
            else:
                paddle_x += math.copysign(max_step, diff)
        else:
            aim_locked = False
            # While ball rises, drift naturally toward a soft anticipation center
            anticipation_x = clamp(0.62 * bx + 0.38 * start_x, paddle_min_x, paddle_max_x)
            diff = anticipation_x - paddle_x
            max_step = 210.0 * SIM_DT
            if abs(diff) <= max_step:
                paddle_x = anticipation_x
            else:
                paddle_x += math.copysign(max_step, diff)

        paddle_x = clamp(paddle_x, paddle_min_x, paddle_max_x)

        # Paddle bounce (or smooth catch at end of loop)
        if vy > 0 and by >= (PADDLE_Y - BALL_R):
            by = PADDLE_Y - BALL_R
            # Guarantee paddle meets ball if wall bounce happened very late
            if abs(bx - paddle_x) > PADDLE_W * 0.44:
                paddle_x = clamp(bx, paddle_min_x, paddle_max_x)

            ball_vertices.append((t, bx, by))
            paddle_samples.append((t, paddle_x))
            last_paddle_sample_t = t
            paddle_hit_times.append(t)

            if t >= active_cutoff:
                caught = True
                catch_t = t
                break

            hit_offset = clamp((bx - paddle_x) / (PADDLE_W / 2.0), -0.82, 0.82)
            bounce_angle = hit_offset * math.radians(64.0)
            vx = BALL_SPEED * math.sin(bounce_angle)
            vy = -BALL_SPEED * math.cos(bounce_angle)
            # Small nudge away from exact zero horizontal speed
            if abs(vx) < 0.14 * BALL_SPEED:
                vx = math.copysign(0.16 * BALL_SPEED, rng.choice([-1.0, 1.0]))
                vy = -math.sqrt(max(BALL_SPEED * BALL_SPEED - vx * vx, 1.0))
            aim_locked = False

        # Fallback catch if the ball happens to stay high past hard_cutoff
        if t >= hard_cutoff and not caught:
            # Steer gently back down toward paddle center to finish cleanly
            ball_vertices.append((t, bx, by))
            paddle_samples.append((t, paddle_x))
            caught = True
            catch_t = t
            break

        # Sample paddle at ~15 Hz for smooth, lightweight SMIL tracking
        if t - last_paddle_sample_t >= (1.0 / 15.0):
            paddle_samples.append((t, paddle_x))
            last_paddle_sample_t = t

    # Seamless loop reset: glide paddle & ball smoothly back to start_x while bricks wave-regenerate
    glide_dur = 1.20
    total_duration = round(catch_t + glide_dur, 2)
    catch_bx = bx
    catch_by = by
    catch_px = paddle_x

    glide_steps = 14
    for i in range(1, glide_steps + 1):
        u = i / glide_steps
        # Smoothstep easing for natural arcade reset
        ease = u * u * (3.0 - 2.0 * u)
        gt = catch_t + u * (total_duration - catch_t)
        gx = catch_bx + (start_x - catch_bx) * ease
        gy = catch_by + ((PADDLE_Y - BALL_R) - catch_by) * ease
        gpx = catch_px + (start_x - catch_px) * ease
        ball_vertices.append((gt, gx, gy))
        paddle_samples.append((gt, gpx))

    # Ensure exact terminal boundary at total_duration
    if ball_vertices[-1][0] < total_duration:
        ball_vertices.append((total_duration, start_x, PADDLE_Y - BALL_R))
    if paddle_samples[-1][0] < total_duration:
        paddle_samples.append((total_duration, start_x))

    return {
        "duration": total_duration,
        "catch_t": catch_t,
        "ball_vertices": ball_vertices,
        "paddle_samples": paddle_samples,
        "paddle_hit_times": paddle_hit_times,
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
            # Replace duplicate keyTime only if at end; otherwise skip micro-duplicate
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

    key_times = ";".join(f"{kt:.5f}".rstrip("0").rstrip(".") if kt not in (0.0, 1.0) else ("0" if kt == 0.0 else "1") for kt, _ in cleaned)
    values = ";".join(val for _, val in cleaned)
    return key_times, values


def build_brick_fill_anim(orig_color: str, hit_t: float, col: int, num_cols: int, catch_t: float, duration: float) -> str:
    """Build compact SMIL fill animation: flash white -> clear to empty -> wave-regenerate."""
    empty_color = LEVEL_COLORS[0]
    flash_color = "#e6edf3"

    t_flash = min(hit_t + 0.04, catch_t - 0.12)
    t_clear = min(hit_t + 0.18, catch_t - 0.04)

    # Stagger regeneration wave smoothly from left to right during the final glide
    wave_frac = col / max(num_cols - 1, 1)
    regen_span = max(duration - catch_t, 0.6)
    t_regen_start = catch_t + 0.10 + wave_frac * (regen_span * 0.48)
    t_regen_end = min(t_regen_start + 0.36, duration - 0.04)

    keyframes = [
        (0.0, orig_color),
        (max(0.002, hit_t), orig_color),
        (t_flash, flash_color),
        (t_clear, empty_color),
        (max(t_clear + 0.02, t_regen_start), empty_color),
        (t_regen_end, orig_color),
        (duration, orig_color),
    ]

    # Ensure strictly increasing normalized keyTimes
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
    """Build subtle specular flash on the paddle top highlight on each ball bounce."""
    if not hit_times:
        return ""
    keyframes = [(0.0, 0.45)]
    for ht in hit_times:
        t0 = max(0.005, ht - 0.01)
        t1 = min(duration - 0.02, ht + 0.02)
        t2 = min(duration - 0.01, ht + 0.16)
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
    ball_vertices = sim_result["ball_vertices"]
    paddle_samples = sim_result["paddle_samples"]
    paddle_hit_times = sim_result["paddle_hit_times"]
    brick_hits = sim_result["brick_hits"]
    num_cols = len(grid)

    # Ball animation series
    ball_kt, ball_x_vals = format_smil_series(ball_vertices, duration, lambda p: f"{p[1]:.1f}")
    _, ball_y_vals = format_smil_series(ball_vertices, duration, lambda p: f"{p[2]:.1f}")

    # Subtle trailing orbs
    trail_specs = [
        (0.032, 3.8, 0.42, "#39d353"),
        (0.064, 3.0, 0.24, "#58a6ff"),
        (0.096, 2.2, 0.12, "#58a6ff"),
    ]
    trail_elements = []
    for lag, tr, opacity, color in trail_specs:
        lagged = build_lagged_trail(ball_vertices, lag, duration)
        t_kt, tx_vals = format_smil_series(lagged, duration, lambda p: f"{p[1]:.1f}")
        _, ty_vals = format_smil_series(lagged, duration, lambda p: f"{p[2]:.1f}")
        x0, y0 = lagged[0][1], lagged[0][2]
        trail_elements.append(
            f'    <circle cx="{x0:.1f}" cy="{y0:.1f}" r="{tr:.1f}" fill="{color}" opacity="{opacity:.2f}">'
            f'<animate attributeName="cx" values="{tx_vals}" keyTimes="{t_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>'
            f'<animate attributeName="cy" values="{ty_vals}" keyTimes="{t_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>'
            f'</circle>'
        )

    # Paddle X-coordinate (left edge of paddle rect = center - PADDLE_W/2)
    pad_kt, pad_x_vals = format_smil_series(
        paddle_samples, duration, lambda p: f"{(p[1] - PADDLE_W / 2.0):.1f}"
    )
    pad_hi_kt, pad_hi_x_vals = format_smil_series(
        paddle_samples, duration, lambda p: f"{(p[1] - PADDLE_W / 2.0 + 6.0):.1f}"
    )
    pad_start_x = paddle_samples[0][1] - PADDLE_W / 2.0
    pad_pulse_anim = build_paddle_pulse_anim(paddle_hit_times, duration)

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
                    f'    <rect x="{x:.1f}" y="{y:.1f}" width="{CELL_SIZE:.0f}" height="{CELL_SIZE:.0f}" rx="2.5" fill="{color}"{stroke_attr}>{anim}</rect>'
                )
            else:
                brick_svg.append(
                    f'    <rect x="{x:.1f}" y="{y:.1f}" width="{CELL_SIZE:.0f}" height="{CELL_SIZE:.0f}" rx="2.5" fill="{color}"{stroke_attr}/>'
                )

    # Intensity legend (top right)
    legend_x0 = 758.0
    legend_squares = []
    for idx in range(5):
        lx = legend_x0 + idx * 14.0
        legend_squares.append(
            f'  <rect x="{lx:.1f}" y="17" width="10" height="10" rx="2" fill="{LEVEL_COLORS[idx]}" stroke="#30363d" stroke-width="0.6"/>'
        )

    ball_x0, ball_y0 = ball_vertices[0][1], ball_vertices[0][2]
    contrib_label = f"{total_contributions:,} contributions in the last year"

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {CANVAS_W:.0f} {CANVAS_H:.0f}" role="img" aria-label="Contribution Breakout activity chart">',
        '  <defs>',
        '    <pattern id="arenaGrid" width="24" height="24" patternUnits="userSpaceOnUse">',
        '      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="#161b22" stroke-width="0.7"/>',
        '    </pattern>',
        '    <linearGradient id="paddleGrad" x1="0%" y1="0%" x2="100%" y2="0%">',
        '      <stop offset="0%" stop-color="#388bfd"/>',
        '      <stop offset="50%" stop-color="#58a6ff"/>',
        '      <stop offset="100%" stop-color="#79c0ff"/>',
        '    </linearGradient>',
        '    <linearGradient id="topAccent" x1="0%" y1="0%" x2="100%" y2="0%">',
        '      <stop offset="0%" stop-color="#30363d" stop-opacity="0"/>',
        '      <stop offset="25%" stop-color="#39d353" stop-opacity="0.7"/>',
        '      <stop offset="50%" stop-color="#58a6ff" stop-opacity="0.85"/>',
        '      <stop offset="75%" stop-color="#39d353" stop-opacity="0.7"/>',
        '      <stop offset="100%" stop-color="#30363d" stop-opacity="0"/>',
        '    </linearGradient>',
        '    <radialGradient id="ballGrad" cx="35%" cy="35%" r="65%">',
        '      <stop offset="0%" stop-color="#ffffff"/>',
        '      <stop offset="65%" stop-color="#f0f6fc"/>',
        '      <stop offset="100%" stop-color="#39d353"/>',
        '    </radialGradient>',
        '    <filter id="paddleGlow" x="-30%" y="-120%" width="160%" height="340%">',
        '      <feGaussianBlur stdDeviation="3.2" result="blur"/>',
        '      <feMerge>',
        '        <feMergeNode in="blur"/>',
        '        <feMergeNode in="SourceGraphic"/>',
        '      </feMerge>',
        '    </filter>',
        '    <filter id="ballGlow" x="-120%" y="-120%" width="340%" height="340%">',
        '      <feGaussianBlur stdDeviation="2.4" result="blur"/>',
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
        '      <animate attributeName="opacity" values="0.45;1;0.45" dur="2.8s" repeatCount="indefinite"/>',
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
        '      <!-- Contribution brick field -->',
        '      <g>',
        *brick_svg,
        '      </g>',
        '      <!-- Glowing cyan paddle -->',
        f'      <rect x="{pad_start_x:.1f}" y="{PADDLE_Y:.1f}" width="{PADDLE_W:.0f}" height="{PADDLE_H:.0f}" rx="4" fill="url(#paddleGrad)" filter="url(#paddleGlow)">',
        f'        <animate attributeName="x" values="{pad_x_vals}" keyTimes="{pad_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
        '      </rect>',
        f'      <rect x="{pad_start_x + 6.0:.1f}" y="{PADDLE_Y + 1.2:.1f}" width="{PADDLE_W - 12.0:.0f}" height="2" rx="1" fill="{PADDLE_HIGHLIGHT}" opacity="0.55">',
        f'        <animate attributeName="x" values="{pad_hi_x_vals}" keyTimes="{pad_hi_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
        f'        {pad_pulse_anim}',
        '      </rect>',
        '      <!-- Ball trail -->',
        *trail_elements,
        '      <!-- Glowing ball -->',
        f'      <circle cx="{ball_x0:.1f}" cy="{ball_y0:.1f}" r="{BALL_R:.1f}" fill="url(#ballGrad)" stroke="{BALL_RIM}" stroke-width="0.9" filter="url(#ballGlow)">',
        f'        <animate attributeName="cx" values="{ball_x_vals}" keyTimes="{ball_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
        f'        <animate attributeName="cy" values="{ball_y_vals}" keyTimes="{ball_kt}" dur="{duration:.2f}s" repeatCount="indefinite"/>',
        '      </circle>',
        '    </g>',
        f'    <rect x="{ARENA_X0:.0f}" y="{ARENA_Y0:.0f}" width="{ARENA_X1 - ARENA_X0:.0f}" height="{ARENA_Y1 - ARENA_Y0:.0f}" rx="8" fill="none" stroke="{SUBTLE_BORDER}" stroke-width="1.2"/>',
        '    <!-- Subtle corner accents -->',
        f'    <path d="M {ARENA_X0:.0f} {ARENA_Y0 + 10:.0f} V {ARENA_Y0 + 8:.0f} Q {ARENA_X0:.0f} {ARENA_Y0:.0f} {ARENA_X0 + 8:.0f} {ARENA_Y0:.0f} H {ARENA_X0 + 14:.0f}" fill="none" stroke="#39d353" stroke-opacity="0.5" stroke-width="1.2"/>',
        f'    <path d="M {ARENA_X1 - 14:.0f} {ARENA_Y1:.0f} H {ARENA_X1 - 8:.0f} Q {ARENA_X1:.0f} {ARENA_Y1:.0f} {ARENA_X1:.0f} {ARENA_Y1 - 8:.0f} V {ARENA_Y1 - 10:.0f}" fill="none" stroke="#58a6ff" stroke-opacity="0.5" stroke-width="1.2"/>',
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
    parser.add_argument("--duration", type=float, default=22.0, help="Target loop duration in seconds (18-25).")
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

    # Diagnostics summary
    active_total = sum(1 for col in grid for lvl in col if lvl > 0)
    cleared = len(sim["brick_hits"])
    size_kb = os.path.getsize(args.output) / 1024.0
    xs = [p[1] for p in sim["ball_vertices"]]
    ys = [p[2] for p in sim["ball_vertices"]]
    pxs = [p[1] for p in sim["paddle_samples"]]

    print(f"Source:          {source}")
    print(f"Grid:            {num_cols} weeks x {ROWS} days ({active_total} active bricks, {total_contributions} contributions)")
    print(f"Simulation:      {sim['duration']:.2f}s loop | {cleared} bricks cleared | {len(sim['paddle_hit_times'])} paddle rallies")
    print(f"Ball bounds:     x=[{min(xs):.1f}, {max(xs):.1f}] (arena {ARENA_X0:.0f}..{ARENA_X1:.0f}), y=[{min(ys):.1f}, {max(ys):.1f}] (arena {ARENA_Y0:.0f}..{ARENA_Y1:.0f})")
    print(f"Paddle bounds:   center x=[{min(pxs):.1f}, {max(pxs):.1f}] (edges [{min(pxs) - PADDLE_W / 2:.1f}, {max(pxs) + PADDLE_W / 2:.1f}])")
    print(f"Output:          {args.output} ({size_kb:.1f} KB)")


if __name__ == "__main__":
    main()
