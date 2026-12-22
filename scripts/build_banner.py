#!/usr/bin/env python3
"""Programmatically generate assets/banner.svg with a left-aligned, zero-flash SMIL typewriter loop."""

import html

FONT_SIZE = 13.4
# Exact advance ratio for Menlo / DejaVu Sans Mono / Liberation Mono (1233 / 2048 em)
CHAR_W = FONT_SIZE * (1233.0 / 2048.0)  # 8.06748 px

PROMPT_X = 98.0
TEXT_X = PROMPT_X + 20.0  # 118.0 — fixed left-aligned start for all 4 lines
CLIP_X = TEXT_X - 1.0     # 117.0 — 1px left ink cushion

TYPE_DT = 0.038
ERASE_DT = 0.018
PRE_GAP = 0.20            # 0.20s post + 0.20s pre = 0.40s clean empty gap between every line
POST_GAP = 0.20

LINES = [
    ("CSE Undergrad @ University of Dhaka", "#58a6ff", "#39d353", 1.85),
    ("Cybersecurity • Security Analysis • Competitive Programming", "#39d353", "#58a6ff", 1.90),
    ("Full-Stack Systems • 3D Simulations & Game Dev", "#79c0ff", "#39d353", 1.85),
    ("Logic is my weapon, creativity is my armor, and the unknown is my battlefield.", "#e6edf3", "#39d353", 2.35),
]


def fmt_kt_float(kf: float) -> str:
    if kf <= 0.0:
        return "0"
    return f"{kf:.5f}".rstrip("0").rstrip(".")


def build_banner(out_path: str = "assets/banner.svg"):
    # Compute exact per-line timing windows
    line_windows = []
    t_curr = 0.0
    for text, txt_col, cur_col, hold_s in LINES:
        n = len(text)
        # Events: (local_offset, k_chars_visible)
        # At local_offset=0.0, k=0 (during PRE_GAP, line opacity is strictly 0)
        events = [(0.0, 0)]
        # k = 1 .. n typing steps
        for k in range(1, n + 1):
            events.append((PRE_GAP + (k - 1) * TYPE_DT, k))
        t_full = PRE_GAP + (n - 1) * TYPE_DT
        t_erase_start = t_full + hold_s
        # k = n-1 .. 0 backspace steps
        for step_idx, k in enumerate(range(n - 1, -1, -1)):
            events.append((t_erase_start + step_idx * ERASE_DT, k))
        # Hold k=0 for POST_GAP so total inter-line empty gap is POST_GAP + PRE_GAP = 0.40s
        slot_dur = t_erase_start + (n - 1) * ERASE_DT + POST_GAP

        t_on = t_curr + PRE_GAP
        t_off = t_curr + t_erase_start + (n - 1) * ERASE_DT

        line_windows.append({
            "text": text,
            "n": n,
            "txt_col": txt_col,
            "cur_col": cur_col,
            "slot_t0": t_curr,
            "slot_t1": t_curr + slot_dur,
            "t_on": t_on,
            "t_off": t_off,
            "events": [(t_curr + dt, k) for dt, k in events],
        })
        t_curr += slot_dur

    total_dur = round(t_curr, 4)

    clip_defs = []
    text_elements = []
    indicator_rects = []
    cursor_x_map = {}     # rounded_kt -> cursor_x_str
    cursor_fill_events = []

    ind_total_w = len(LINES) * 12 + (len(LINES) - 1) * 6
    ind_x0 = 450.0 - ind_total_w / 2.0

    for idx, lw in enumerate(line_windows):
        n = lw["n"]

        # Build deduplicated discrete keyTime -> k map for this line
        kt_to_k = {0.0: 0}
        for et, k in lw["events"]:
            kf = round(et / total_dur, 5)
            if 0.0 <= kf < 1.0:
                kt_to_k[kf] = k

        sorted_kts = sorted(kt_to_k.keys())

        # Verify exact kt_on (0 -> 1) and kt_off (1 -> 0) from quantized keyTimes
        kt_on = None
        kt_off = None
        prev_k = 0
        for kf in sorted_kts:
            curr_k = kt_to_k[kf]
            if prev_k == 0 and curr_k > 0 and kt_on is None:
                kt_on = kf
            if prev_k > 0 and curr_k == 0 and kt_on is not None and kt_off is None:
                kt_off = kf
            prev_k = curr_k

        assert kt_on is not None and kt_off is not None and 0.0 < kt_on < kt_off < 1.0

        # ClipPath discrete widths: strictly 0 whenever k == 0
        c_kts = []
        c_vals = []
        for kf in sorted_kts:
            k = kt_to_k[kf]
            if k == 0:
                wv = 0.0
            elif k == n:
                wv = (TEXT_X - CLIP_X) + k * CHAR_W + 4.0  # Extra right cushion on full line
            else:
                wv = (TEXT_X - CLIP_X) + k * CHAR_W + 0.35
            c_kts.append(fmt_kt_float(kf))
            c_vals.append("0" if wv == 0.0 else f"{wv:.1f}")

            # Record global cursor X at this exact quantized keyTime
            cx = TEXT_X + k * CHAR_W + 2.0
            cursor_x_map[kf] = f"{cx:.1f}"

        clip_defs.append(
            f'    <clipPath id="typeClip{idx}">\n'
            f'      <rect x="{CLIP_X:.1f}" y="104" width="0" height="34">\n'
            f'        <animate attributeName="width" calcMode="discrete" values="{";".join(c_vals)}" keyTimes="{";".join(c_kts)}" dur="{total_dur:.2f}s" repeatCount="indefinite"/>\n'
            f'      </rect>\n'
            f'    </clipPath>'
        )

        # CRITICAL: opacity is 0 at t=0, flips to 1 ONLY at exact kt_on (when k=1), and back to 0 at exact kt_off (when k=0)
        op_kts = f"0;{fmt_kt_float(kt_on)};{fmt_kt_float(kt_off)}"
        escaped_text = html.escape(lw["text"])
        text_elements.append(
            f'    <text x="{TEXT_X:.1f}" y="126.5" opacity="0" clip-path="url(#typeClip{idx})" class="term-text" fill="{lw["txt_col"]}">{escaped_text}'
            f'<animate attributeName="opacity" calcMode="discrete" values="0;1;0" keyTimes="{op_kts}" dur="{total_dur:.2f}s" repeatCount="indefinite"/>'
            f'</text>'
        )

        # Slot transitions for cursor accent color & 4-pill cycle indicator
        slot_kf0 = round(lw["slot_t0"] / total_dur, 5)
        slot_kf1 = round(lw["slot_t1"] / total_dur, 5)
        cursor_fill_events.append((slot_kf0, lw["cur_col"]))

        ix = ind_x0 + idx * 18.0
        active_col = lw["cur_col"]
        if idx == 0:
            ind_vals = f"{active_col};#21262d"
            ind_kts = f"0;{fmt_kt_float(slot_kf1)}"
        elif idx == len(line_windows) - 1:
            ind_vals = f"#21262d;{active_col}"
            ind_kts = f"0;{fmt_kt_float(slot_kf0)}"
        else:
            ind_vals = f"#21262d;{active_col};#21262d"
            ind_kts = f"0;{fmt_kt_float(slot_kf0)};{fmt_kt_float(slot_kf1)}"

        indicator_rects.append(
            f'    <rect x="{ix:.1f}" y="163" width="12" height="3" rx="1.5" fill="#21262d">'
            f'<animate attributeName="fill" calcMode="discrete" values="{ind_vals}" keyTimes="{ind_kts}" dur="{total_dur:.2f}s" repeatCount="indefinite"/>'
            f'</rect>'
        )

    # Assemble global cursor discrete X schedule (compress consecutive identical positions cleanly except t=0)
    sorted_cur_kfs = sorted(cursor_x_map.keys())
    cur_kts = []
    cur_x_vals = []
    prev_cx = None
    for kf in sorted_cur_kfs:
        cx_str = cursor_x_map[kf]
        if kf == 0.0 or cx_str != prev_cx:
            cur_kts.append(fmt_kt_float(kf))
            cur_x_vals.append(cx_str)
            prev_cx = cx_str

    cf_kts = [fmt_kt_float(kf) for kf, _ in cursor_fill_events]
    cf_vals = [col for _, col in cursor_fill_events]

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 900 190" role="img" aria-label="Mohammad Mahmudul Kabir Fahmid - CSE Undergrad at University of Dhaka">
  <defs>
    <!-- Subtle architectural grid -->
    <pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse">
      <path d="M 30 0 L 0 0 0 30" fill="none" stroke="#21262d" stroke-width="0.8"/>
    </pattern>

    <radialGradient id="gridMaskGrad" cx="50%" cy="48%" r="58%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.32"/>
      <stop offset="65%" stop-color="#ffffff" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.14"/>
    </radialGradient>
    <mask id="gridMask">
      <rect width="900" height="190" fill="url(#gridMaskGrad)"/>
    </mask>

    <!-- Ambient dark-mode glows -->
    <radialGradient id="glowEmerald" cx="13%" cy="20%" r="38%">
      <stop offset="0%" stop-color="#39d353" stop-opacity="0.15"/>
      <stop offset="60%" stop-color="#39d353" stop-opacity="0.03"/>
      <stop offset="100%" stop-color="#39d353" stop-opacity="0"/>
    </radialGradient>

    <radialGradient id="glowCyan" cx="87%" cy="80%" r="40%">
      <stop offset="0%" stop-color="#58a6ff" stop-opacity="0.16"/>
      <stop offset="60%" stop-color="#58a6ff" stop-opacity="0.03"/>
      <stop offset="100%" stop-color="#58a6ff" stop-opacity="0"/>
    </radialGradient>

    <!-- Animated light shimmer across main title -->
    <linearGradient id="titleShimmer" gradientUnits="userSpaceOnUse" x1="-380" y1="0" x2="140" y2="0">
      <stop offset="0%" stop-color="#f0f6fc"/>
      <stop offset="32%" stop-color="#f0f6fc"/>
      <stop offset="45%" stop-color="#79c0ff"/>
      <stop offset="52%" stop-color="#ffffff"/>
      <stop offset="60%" stop-color="#56d364"/>
      <stop offset="74%" stop-color="#f0f6fc"/>
      <stop offset="100%" stop-color="#f0f6fc"/>
      <animate attributeName="x1" values="-380;880" dur="4.8s" repeatCount="indefinite"/>
      <animate attributeName="x2" values="140;1400" dur="4.8s" repeatCount="indefinite"/>
    </linearGradient>

    <linearGradient id="accentLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#39d353" stop-opacity="0"/>
      <stop offset="22%" stop-color="#39d353" stop-opacity="0.95"/>
      <stop offset="50%" stop-color="#58a6ff" stop-opacity="1"/>
      <stop offset="78%" stop-color="#39d353" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#58a6ff" stop-opacity="0"/>
    </linearGradient>

    <linearGradient id="topEdgeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#30363d" stop-opacity="0"/>
      <stop offset="20%" stop-color="#39d353" stop-opacity="0.8"/>
      <stop offset="50%" stop-color="#58a6ff" stop-opacity="0.9"/>
      <stop offset="80%" stop-color="#39d353" stop-opacity="0.8"/>
      <stop offset="100%" stop-color="#30363d" stop-opacity="0"/>
    </linearGradient>

    <linearGradient id="scanBeam" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#58a6ff" stop-opacity="0"/>
      <stop offset="50%" stop-color="#58a6ff" stop-opacity="0.85"/>
      <stop offset="100%" stop-color="#39d353" stop-opacity="0"/>
    </linearGradient>

    <filter id="pulseGlow" x="-150%" y="-150%" width="400%" height="400%">
      <feGaussianBlur stdDeviation="2.2" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>

    <clipPath id="cardClip">
      <rect x="1" y="1" width="898" height="188" rx="12"/>
    </clipPath>

{chr(10).join(clip_defs)}
  </defs>

  <style>
    .title {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
      font-size: 32px;
      font-weight: 700;
      letter-spacing: -0.4px;
      fill: url(#titleShimmer);
    }}
    .term-prompt {{
      font-family: Menlo, Monaco, "DejaVu Sans Mono", "Liberation Mono", "Courier New", monospace;
      font-size: 14px;
      font-weight: 700;
      fill: #39d353;
    }}
    .term-text {{
      font-family: Menlo, Monaco, "DejaVu Sans Mono", "Liberation Mono", "Courier New", monospace;
      font-size: {FONT_SIZE}px;
      font-weight: 500;
    }}
    .hud-trace {{
      fill: none;
      stroke: #30363d;
      stroke-width: 1.1;
      stroke-linecap: round;
      stroke-linejoin: round;
    }}
    .hud-bracket {{
      fill: none;
      stroke: #30363d;
      stroke-width: 1.4;
      stroke-linecap: round;
      stroke-linejoin: round;
    }}
  </style>

  <g clip-path="url(#cardClip)">
    <rect width="900" height="190" fill="#0d1117"/>
    <rect width="900" height="190" fill="url(#grid)" mask="url(#gridMask)"/>
    <rect width="900" height="190" fill="url(#glowEmerald)"/>
    <rect width="900" height="190" fill="url(#glowCyan)"/>

    <!-- Top glowing rail + animated scanner -->
    <rect x="0" y="0" width="900" height="2" fill="url(#topEdgeGrad)"/>
    <rect x="-180" y="0" width="180" height="2" fill="url(#scanBeam)">
      <animate attributeName="x" from="-180" to="900" dur="5.8s" repeatCount="indefinite"/>
    </rect>

    <!-- Left circuit traces + traveling glowing data pulses -->
    <g opacity="0.88">
      <path class="hud-trace" d="M 18 48 H 54 L 68 62 H 92"/>
      <path class="hud-trace" d="M 18 90 H 66"/>
      <path class="hud-trace" d="M 18 144 H 46 L 58 130 H 68"/>

      <path d="M 18 48 H 54 L 68 62 H 92" fill="none" stroke="#39d353" stroke-width="1.5" stroke-linecap="round" stroke-dasharray="16 90">
        <animate attributeName="stroke-dashoffset" from="106" to="0" dur="2.6s" repeatCount="indefinite"/>
      </path>
      <path d="M 18 144 H 46 L 58 130 H 68" fill="none" stroke="#58a6ff" stroke-width="1.5" stroke-linecap="round" stroke-dasharray="14 86">
        <animate attributeName="stroke-dashoffset" from="100" to="0" dur="3.1s" begin="0.9s" repeatCount="indefinite"/>
      </path>
      <circle r="2.2" fill="#39d353" filter="url(#pulseGlow)">
        <animateMotion dur="2.6s" repeatCount="indefinite" path="M 18 48 H 54 L 68 62 H 92"/>
      </circle>
      <circle r="2.0" fill="#58a6ff" filter="url(#pulseGlow)">
        <animateMotion dur="2.9s" begin="1.2s" repeatCount="indefinite" path="M 18 90 H 66"/>
      </circle>

      <circle cx="92" cy="62" r="2.5" fill="#39d353">
        <animate attributeName="opacity" values="0.35;1;0.35" dur="2.6s" repeatCount="indefinite"/>
      </circle>
      <circle cx="66" cy="90" r="2.2" fill="#58a6ff" opacity="0.8"/>
      <circle cx="68" cy="130" r="2.2" fill="#39d353" opacity="0.65"/>
    </g>

    <!-- Right circuit traces + traveling glowing data pulses -->
    <g opacity="0.88">
      <path class="hud-trace" d="M 882 48 H 846 L 832 62 H 808"/>
      <path class="hud-trace" d="M 882 90 H 834"/>
      <path class="hud-trace" d="M 882 144 H 854 L 842 130 H 832"/>

      <path d="M 882 48 H 846 L 832 62 H 808" fill="none" stroke="#58a6ff" stroke-width="1.5" stroke-linecap="round" stroke-dasharray="16 90">
        <animate attributeName="stroke-dashoffset" from="106" to="0" dur="2.8s" begin="0.5s" repeatCount="indefinite"/>
      </path>
      <path d="M 882 144 H 854 L 842 130 H 832" fill="none" stroke="#39d353" stroke-width="1.5" stroke-linecap="round" stroke-dasharray="14 86">
        <animate attributeName="stroke-dashoffset" from="100" to="0" dur="3.0s" begin="1.4s" repeatCount="indefinite"/>
      </path>
      <circle r="2.2" fill="#58a6ff" filter="url(#pulseGlow)">
        <animateMotion dur="2.8s" begin="0.5s" repeatCount="indefinite" path="M 882 48 H 846 L 832 62 H 808"/>
      </circle>
      <circle r="2.0" fill="#39d353" filter="url(#pulseGlow)">
        <animateMotion dur="3.0s" begin="1.4s" repeatCount="indefinite" path="M 882 144 H 854 L 842 130 H 832"/>
      </circle>

      <circle cx="808" cy="62" r="2.2" fill="#58a6ff" opacity="0.7"/>
      <circle cx="834" cy="90" r="2.2" fill="#39d353" opacity="0.8"/>
      <circle cx="832" cy="130" r="2.5" fill="#58a6ff">
        <animate attributeName="opacity" values="0.35;1;0.35" dur="3.0s" begin="1.1s" repeatCount="indefinite"/>
      </circle>
    </g>

    <!-- Corner HUD brackets -->
    <path class="hud-bracket" d="M 14 28 V 14 H 28"/>
    <path class="hud-bracket" d="M 872 14 H 886 V 28"/>
    <path class="hud-bracket" d="M 14 162 V 176 H 28"/>
    <path class="hud-bracket" d="M 872 176 H 886 V 162"/>
    <rect x="13" y="13" width="3" height="3" rx="0.5" fill="#39d353"/>
    <rect x="884" y="174" width="3" height="3" rx="0.5" fill="#58a6ff"/>

    <!-- Top center telemetry pip -->
    <g transform="translate(450, 23)">
      <line x1="-54" y1="0" x2="-14" y2="0" stroke="#21262d" stroke-width="1"/>
      <line x1="14" y1="0" x2="54" y2="0" stroke="#21262d" stroke-width="1"/>
      <circle cx="-6" cy="0" r="2.2" fill="#39d353">
        <animate attributeName="opacity" values="0.4;1;0.4" dur="2.4s" repeatCount="indefinite"/>
      </circle>
      <circle cx="6" cy="0" r="2.2" fill="#58a6ff">
        <animate attributeName="opacity" values="1;0.4;1" dur="2.4s" repeatCount="indefinite"/>
      </circle>
    </g>

    <!-- Main Name with Shimmer Sweep -->
    <text x="450" y="64" text-anchor="middle" class="title">Mohammad Mahmudul Kabir Fahmid</text>

    <!-- Emerald-to-cyan divider -->
    <rect x="270" y="77" width="360" height="2" rx="1" fill="url(#accentLine)"/>

    <!-- Recessed Terminal Console Bar -->
    <rect x="80" y="96" width="740" height="50" rx="10" fill="#090d13" stroke="#21262d" stroke-width="1.2"/>
    <path d="M 80 108 V 106 Q 80 96 90 96 H 96" fill="none" stroke="#39d353" stroke-opacity="0.55" stroke-width="1.2"/>
    <path d="M 804 146 H 810 Q 820 146 820 136 V 134" fill="none" stroke="#58a6ff" stroke-opacity="0.55" stroke-width="1.2"/>

    <!-- Static Fixed Left-Aligned Terminal Prompt (Never Jumps) -->
    <text x="{PROMPT_X:.1f}" y="126.5" class="term-prompt">&gt;</text>

    <!-- Cycling Typewriter Lines (Strictly opacity=0 whenever visible_chars==0) -->
{chr(10).join(text_elements)}

    <!-- Synchronized Moving & Blinking Terminal Block Cursor -->
    <rect x="{cur_x_vals[0]}" y="113" width="7.4" height="16" rx="1.5" fill="{cf_vals[0]}">
      <animate attributeName="x" calcMode="discrete" values="{";".join(cur_x_vals)}" keyTimes="{";".join(cur_kts)}" dur="{total_dur:.2f}s" repeatCount="indefinite"/>
      <animate attributeName="fill" calcMode="discrete" values="{";".join(cf_vals)}" keyTimes="{";".join(cf_kts)}" dur="{total_dur:.2f}s" repeatCount="indefinite"/>
      <animate attributeName="opacity" values="1;1;0.18;0.18" keyTimes="0;0.52;0.55;1" dur="0.72s" repeatCount="indefinite"/>
    </rect>

    <!-- 4-Line Cycle Progress Indicators -->
{chr(10).join(indicator_rects)}
  </g>

  <rect x="1" y="1" width="898" height="188" rx="12" fill="none" stroke="#30363d" stroke-width="1.2"/>
</svg>
'''
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"Generated {out_path}: {len(svg)/1024:.1f} KB, cycle={total_dur:.2f}s, cursor_steps={len(cur_x_vals)}")


if __name__ == "__main__":
    build_banner("assets/banner.svg")
