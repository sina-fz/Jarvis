"""The "Alive" look: a 3D hologram of light that keeps changing shape.

Everything is made of tiny points. Every frame we work out where each point is
in 3D, tilt the whole thing, flatten it onto the screen, add up the light on a
grid, and turn the amount of light into color.
Points placed close together in a row look like a dash or a ribbon.
"""

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter

from jarvis.orb_art import PALETTES, RING, SIZE

TAU = 2 * np.pi
BLUR = 6  # glow is made on a grid this many times smaller

# How many pieces each part has, and how many points make up one piece
RING_DASHES, DASH_POINTS = 1250, 5
THREADS, THREAD_POINTS = 3, 420
SPOKES, SPOKE_POINTS = 28, 20
STRANDS, STRAND_POINTS = 13, 95  # strands per ribbon
LOOPS, LOOP_POINTS = 9, 90
STREAKS, STREAK_POINTS = 55, 16
LINKS, LINK_POINTS = 95, 26  # broken lines joining the core to the rings
ARCS, ARC_POINTS = 44, 40  # thin curves filling the space in between
FADERS, FADER_POINTS = 9, 110  # lines on the outer ring that glow and fade away
DEBRIS = 380  # dashes floating inside the ring
DUST = 1100  # single dots filling the whole ball

# There are three rings at different depths: (share, radius change, depth).
# Positive depth is closer to you.
RING_LEVELS = np.array([(0.56, 0, 0), (0.24, -24, 24), (0.20, 15, -22)], dtype=np.float32)

CAMERA = 340  # how far away the viewer is; smaller exaggerates the 3D

# Each ribbon curves from one angle to another while its radius changes.
# Angles run clockwise from the right: 1.6 is the bottom, 3.1 the left.
# (start angle, end angle, start radius, end radius, brightness)
RIBBONS = np.array([
    (1.35, 4.10, 58, 50, 1.0),  # long sweep down the left side
    (3.80, 6.20, 46, 50, 0.7),  # over the top
    (3.05, 6.00, 52, 15, 1.1),  # spirals into the core
], dtype=np.float32)

# A yellower gold than the painted looks use
COLORS = {**PALETTES, "gold": ((130, 55, 5), (250, 160, 35), (255, 240, 165))}


def _color_table(palette):
    """256 colors from no light to full light, for one palette."""
    light = np.linspace(0, 1, 256)
    solid = np.minimum(1, light * 1.7)
    red, green, blue = (np.interp(light**1.2, (0, 0.5, 1), c) for c in zip(*COLORS[palette]))
    # Qt wants blue, green, red, alpha, with colors already dimmed by alpha.
    return np.stack([blue * solid, green * solid, red * solid, 255 * solid], axis=1)


class AliveOrb:
    def __init__(self, scale):
        self._scale = scale
        # Round up so the glow grid divides evenly.
        self._pixels = int(np.ceil(SIZE * scale / BLUR)) * BLUR
        self._tables = {palette: _color_table(palette) for palette in PALETTES}
        self._flow = 0.0  # drives all the shape changes; runs faster with more energy
        self._spin = 0.0
        self._energy = 0.0
        self._glow = 1.0

        rng = np.random.default_rng(7)

        def column(values):
            """One value per piece, shaped so it applies to every point in that piece."""
            return np.asarray(values, dtype=np.float32)[:, None]

        def sparkle(count):
            """Mostly dim pieces with a few bright ones."""
            return column(0.12 + 1.6 * rng.random(count) ** 4)

        along = np.linspace(-0.5, 0.5, DASH_POINTS, dtype=np.float32)

        self._ring_angle = column(rng.uniform(0, TAU, RING_DASHES))
        level = RING_LEVELS[rng.choice(len(RING_LEVELS), RING_DASHES, p=RING_LEVELS[:, 0] / RING_LEVELS[:, 0].sum())]
        self._ring_level = level[:, 1:2]
        self._ring_depth = level[:, 2:3] + column(rng.normal(0, 5, RING_DASHES))
        # Mostly tight to the ring, with some pieces flung far out
        self._ring_offset = column(np.clip(rng.standard_t(2.5, RING_DASHES), -6, 7))
        self._ring_phase = column(rng.uniform(0, TAU, RING_DASHES))
        self._ring_dash = along * column(rng.uniform(1, 7, RING_DASHES))
        self._ring_slant = along * column(rng.normal(0, 2, RING_DASHES))

        self._thread_angle = np.linspace(0, TAU, THREAD_POINTS, endpoint=False, dtype=np.float32)
        self._thread_id = column(range(THREADS))

        # Most spokes stick out on the left, a few at the top
        self._spoke_angle = column(np.r_[rng.uniform(1.9, 3.7, SPOKES - 6), rng.uniform(4.3, 5.0, 6)])
        self._spoke_phase = column(rng.uniform(0, TAU, SPOKES))
        self._spoke_step = np.linspace(0, 1, SPOKE_POINTS, dtype=np.float32)

        self._ribbon = np.repeat(RIBBONS, STRANDS, axis=0)
        self._ribbon_id = column(np.repeat(np.arange(len(RIBBONS)), STRANDS))
        count = len(self._ribbon)
        self._strand_offset = column(rng.normal(0, 1, count))
        self._strand_phase = column(rng.uniform(0, TAU, count))
        self._strand_step = np.linspace(0, 1, STRAND_POINTS, dtype=np.float32)

        self._loop_step = np.linspace(0, TAU, LOOP_POINTS, endpoint=False, dtype=np.float32)
        self._loop_size = column(rng.uniform(9, 19, LOOPS))
        self._loop_phase = column(rng.uniform(0, TAU, LOOPS))

        self._streak_y = column(rng.normal(0, 21, STREAKS))
        self._streak_x = column(rng.uniform(-45, 45, STREAKS))
        self._streak_phase = column(rng.uniform(0, TAU, STREAKS))
        self._streak_step = np.linspace(-0.5, 0.5, STREAK_POINTS, dtype=np.float32)

        self._streak_depth = column(rng.uniform(-35, 35, STREAKS))

        self._link_angle = column(rng.uniform(0, TAU, LINKS))
        self._link_phase = column(rng.uniform(0, TAU, LINKS))
        self._link_level = RING_LEVELS[rng.integers(0, len(RING_LEVELS), LINKS)]
        first, last = np.sort(rng.random((2, LINKS)), axis=0)
        self._link_step = column(first) + column(last - first) * np.linspace(
            0, 1, LINK_POINTS, dtype=np.float32
        )

        self._arc_radius = column(rng.uniform(26, 84, ARCS))
        self._arc_depth = column(rng.uniform(-40, 40, ARCS))
        self._arc_phase = column(rng.uniform(0, TAU, ARCS))
        self._arc_step = column(rng.uniform(0.5, 2.2, ARCS)) * np.linspace(
            0, 1, ARC_POINTS, dtype=np.float32
        )

        self._dust_angle = rng.uniform(0, TAU, DUST).astype(np.float32)
        self._dust_radius = (100 * rng.random(DUST) ** 0.6).astype(np.float32)
        self._dust_depth = rng.uniform(-45, 45, DUST).astype(np.float32)
        self._dust_phase = rng.uniform(0, TAU, DUST).astype(np.float32)

        self._debris_depth = column(rng.uniform(-45, 45, DEBRIS))
        self._debris_angle = column(rng.uniform(0, TAU, DEBRIS))
        self._debris_radius = column(rng.uniform(28, 80, DEBRIS))
        self._debris_phase = column(rng.uniform(0, TAU, DEBRIS))
        self._debris_dash = along * column(rng.uniform(1, 6, DEBRIS))

        # How bright each point is, in the same order _positions returns them
        fade_out = np.sin(np.pi * self._strand_step).clip(0) ** 0.6  # ribbons taper at both ends
        gaps = rng.random((SPOKES, SPOKE_POINTS)) > 0.3
        self._light = np.concatenate([part.ravel() for part in (
            0.75 * sparkle(RING_DASHES) * np.ones(DASH_POINTS),
            0.5 * rng.random((THREADS, THREAD_POINTS)) ** 2,
            0.7 * (0.4 + sparkle(SPOKES)) * gaps * (1 - 0.6 * self._spoke_step),
            0.17 * self._ribbon[:, 4:5] * (0.5 + rng.random((count, 1))) * fade_out,
            0.42 * np.ones((LOOPS, LOOP_POINTS)),
            0.3 * sparkle(STREAKS) * (1 - 4 * self._streak_step**2),
            0.65 * sparkle(DEBRIS) * np.ones(DASH_POINTS),
            0.26 * (0.3 + sparkle(LINKS)) * (rng.random((LINKS, LINK_POINTS)) > 0.3),
            0.16 * (0.4 + rng.random((ARCS, 1))) * (rng.random((ARCS, ARC_POINTS)) > 0.2),
            0.7 * sparkle(DUST),
        )]).astype(np.float32)
        self._twinkle = rng.uniform(0, TAU, self._light.size).astype(np.float32)

        # Faders use their own random numbers, so changing them leaves the rest alone
        rng = np.random.default_rng(3)
        self._fader_angle = column(TAU * (np.arange(FADERS) + rng.random(FADERS)) / FADERS)
        self._fader_length = column(rng.uniform(0.6, 1.3, FADERS))
        self._fader_offset = column(rng.uniform(-4, 9, FADERS))
        self._fader_phase = column(rng.permutation(FADERS) * TAU / FADERS)  # they take turns
        self._fader_step = np.linspace(0, 1, FADER_POINTS, dtype=np.float32)
        self._fader_light = 0.6 * np.sin(np.pi * self._fader_step).clip(0) ** 0.7

    def advance(self, step, spin, energy, glow):
        self._glow = glow
        self._energy = energy
        self._flow += step * (0.5 + 2.0 * energy)
        self._spin += step * spin

    def _voice(self, angle):
        """Ripples that run around the orb. Step 5 can feed in the real voice."""
        t = self._flow
        return np.abs(np.sin(angle * 4 + t * 3.1) * np.sin(angle * 7 - t * 2.3))

    def _bent_radius(self, angle):
        """The ring's outline: a circle with dents that wander and grow with energy."""
        t = self._flow
        dents = (
            2.4 * np.sin(angle + t * 0.31)
            + 2.0 * np.sin(angle * 2 - t * 0.43)
            + 1.1 * np.sin(angle * 5 + t * 0.71)
        )
        return RING - 3 + dents * (1 + 0.6 * self._energy) + 6 * self._energy * self._voice(angle)

    def _positions(self):
        """Where every point is in 3D, before tilting."""
        t, energy, spin = self._flow, self._energy, self._spin
        xs, ys, zs = [], [], []

        def add(x, y, z):
            shape = np.broadcast_shapes(np.shape(x), np.shape(y), np.shape(z))
            for values, part in ((xs, x), (ys, y), (zs, z)):
                values.append(np.broadcast_to(part, shape).ravel())

        def add_polar(angle, radius, depth):
            add(radius * np.cos(angle), radius * np.sin(angle), depth)

        # Rings: dashes that gather into patches, and the patches slowly travel
        a = self._ring_angle
        a = a + 0.30 * np.sin(a * 2 + t * 0.37) + 0.06 * np.sin(a * 5 - t * 0.53)
        spread = 2.0 + 1.2 * (1 + np.sin(a * 2 - t * 0.29)) * (1 + 0.5 * energy)
        offset = self._ring_offset + 0.35 * np.sin(t * 0.9 + self._ring_phase)
        r = self._bent_radius(a) + self._ring_level + offset * spread
        depth = self._ring_depth + 5 * np.sin(a * 3 + t * 0.6)
        add_polar(a + self._ring_dash / RING + spin * 0.4, r + self._ring_slant, depth)

        # Threads: thin wavy lines running around the ring
        a, n = self._thread_angle, self._thread_id
        waves = np.sin(a * 15 + t * 0.8 + n * 2) * np.sin(a * 4 - t * 0.5 + n)
        r = self._bent_radius(a) + (n - 1) * 6 + 3 * waves
        add_polar(a + spin * 0.4, r, (n - 1) * 9 + 5 * np.sin(a * 3 + t * 0.6))

        # Spokes: each one grows and shrinks at its own pace, leaning away from you
        a = self._spoke_angle + 0.10 * np.sin(t * 0.4 + self._spoke_phase)
        reach = 9 + 8 * (1 + np.sin(t * 0.8 + self._spoke_phase)) + 8 * energy * self._voice(a)
        r = self._bent_radius(a) + 2 + reach * self._spoke_step
        add_polar(a + spin * 0.4, r, -22 * self._spoke_step)

        # Ribbons: bundles of strands that fan out, tighten and weave through the depth
        n, u = self._ribbon_id, self._strand_step
        first, last, r_first, r_last = (self._ribbon[:, i : i + 1] for i in range(4))
        swing = 0.35 * np.sin(t * 0.27 + n * 2.1)
        stretch = 1 + 0.18 * np.sin(t * 0.33 + n * 1.3)
        a = first + swing + (last - first) * stretch * u + 0.05 * np.sin(self._strand_phase)
        r = r_first + (r_last - r_first) * u + 5 * np.sin(u * 4 + t * 0.41 + n * 1.7)
        r = r + self._strand_offset * (0.7 + 2.0 * np.sin(u * 3 + t * 0.35 + n) ** 2)
        r = r + 2.5 * energy * np.sin(u * 16 - t * 4 + n)  # shivers while talking
        depth = 30 * np.sin(u * 3.5 + t * 0.3 + n * 2) + 2 * self._strand_offset
        add_polar(a - spin * 0.7, r, depth)

        # Core: a hollow swirl of loops that tilt and drift around each other
        u, p = self._loop_step, self._loop_phase
        size = self._loop_size * (1 + 0.12 * np.sin(t * 0.7 + p) + 0.3 * energy * np.sin(t * 2.7 + p))
        turn = p + t * 0.25 + spin * 0.8
        across = size * np.cos(u)
        down = size * (0.72 + 0.2 * np.sin(t * 0.5 + p * 2)) * np.sin(u)
        middle_x = 2.5 * np.cos(p + t * 0.4) + 4 * np.sin(t * 0.33)
        middle_y = 2.5 * np.sin(p + t * 0.4) + 4 * np.cos(t * 0.27)
        add(
            across * np.cos(turn) - down * np.sin(turn) + middle_x,
            across * np.sin(turn) + down * np.cos(turn) + middle_y,
            0.7 * size * np.sin(u + p * 3 + t * 0.3),
        )

        # Streaks: level scan lines that slide sideways
        length = 14 + 12 * np.sin(t * 0.5 + self._streak_phase)
        center = self._streak_x + 9 * np.sin(t * 0.35 + self._streak_phase * 2)
        add(center + length * self._streak_step, self._streak_y, self._streak_depth)

        # Debris: small dashes floating between the core and the rings
        a = self._debris_angle + 0.3 * np.sin(t * 0.3 + self._debris_phase) - spin * 0.2
        r = self._debris_radius + 6 * np.sin(t * 0.5 + self._debris_phase * 2)
        add_polar(a + self._debris_dash / self._debris_radius, r, self._debris_depth)

        # Links: broken lines from the core out to one of the three rings
        a = self._link_angle + 0.15 * np.sin(t * 0.35 + self._link_phase)
        u = np.clip(self._link_step + 0.15 * np.sin(t * 0.6 + self._link_phase), 0, 1)
        end = self._bent_radius(a) + self._link_level[:, 1:2]
        bend = 0.25 * np.sin(u * 3 + t * 0.4 + self._link_phase)
        add_polar(a + bend + spin * 0.4, 18 + (end - 18) * u, self._link_level[:, 2:3] * u)

        # Arcs: thin curves that fill the space in between
        a = self._arc_phase + self._arc_step + 0.5 * np.sin(t * 0.25 + self._arc_phase * 2)
        r = self._arc_radius + 3 * np.sin(t * 0.4 + self._arc_phase)
        add_polar(a - spin * 0.3, r, self._arc_depth)

        # Dust: single dots drifting through the whole ball
        a = self._dust_angle + 0.25 * np.sin(t * 0.3 + self._dust_phase) + spin * 0.15
        r = self._dust_radius + 4 * np.sin(t * 0.5 + self._dust_phase * 2)
        add_polar(a, r, self._dust_depth)

        # Faders: a few gently wavy lines sliding along the outer ring
        u, p = self._fader_step, self._fader_phase
        a = self._fader_angle + self._fader_length * u + t * 0.06
        r = self._bent_radius(a) + self._fader_offset
        r = r + 1.8 * np.sin(u * 11 + t * 0.9 + p) + 1.0 * np.sin(u * 23 - t * 0.7 + p)
        add_polar(a + spin * 0.4, r, 5 * np.sin(a * 3 + t * 0.6))

        return np.concatenate(xs), np.concatenate(ys), np.concatenate(zs)

    def _project(self, x, y, z):
        """Tilt the hologram in space and flatten it, so closer points spread out."""
        t = self._flow
        turn = 0.42 * np.sin(t * 0.36) + 0.10 * np.sin(t * 0.83)  # left and right
        nod = 0.30 + 0.24 * np.sin(t * 0.29 + 1)  # up and down
        x, z = x * np.cos(turn) + z * np.sin(turn), z * np.cos(turn) - x * np.sin(turn)
        y, z = y * np.cos(nod) - z * np.sin(nod), z * np.cos(nod) + y * np.sin(nod)
        zoom = CAMERA / (CAMERA - z)
        nearness = np.clip(0.85 + z / 75, 0.25, 1.8)  # closer points are brighter
        return x * zoom, y * zoom, nearness

    def _light_grid(self):
        """Add up every point's light. Each point is shared between the 4 nearest pixels."""
        size = self._pixels
        x, y, nearness = self._project(*self._positions())
        x = x * self._scale + size / 2
        y = y * self._scale + size / 2
        inside = (x > 1) & (x < size - 3) & (y > 1) & (y < size - 3)
        x, y = np.where(inside, x, 1), np.where(inside, y, 1)
        left, top = x.astype(np.int64), y.astype(np.int64)
        fx, fy = x - left, y - top
        light = self._light * (0.9 + 0.4 * np.sin(self._flow * 2.5 + self._twinkle))
        # Each fader glows, disappears completely, then comes back
        glow = np.sin(self._flow * 0.7 + self._fader_phase).clip(0) ** 1.5
        light = np.concatenate([light, (glow * self._fader_light).ravel()])
        light = light * self._glow * nearness * inside * self._scale**2  # sharper screens have more, smaller pixels
        corner = top * size + left
        where = np.concatenate([corner, corner + 1, corner + size, corner + size + 1])
        amount = np.concatenate([
            light * (1 - fx) * (1 - fy), light * fx * (1 - fy), light * (1 - fx) * fy, light * fx * fy,
        ])
        return np.bincount(where, amount, size * size).reshape(size, size)

    def draw(self, painter, old_palette, palette, fade):
        table = self._tables[old_palette] * (1 - fade) + self._tables[palette] * fade
        # Pack each color into one number, which is faster to look up.
        table = table.astype(np.uint8).view(np.uint32).ravel()
        grid = self._light_grid().astype(np.float32)
        small = grid.reshape(self._pixels // BLUR, BLUR, self._pixels // BLUR, BLUR).mean(axis=(1, 3))

        side = self._pixels / self._scale
        target = QRectF(-side / 2, -side / 2, side, side)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        self._draw_grid(painter, target, small * 1.5, table)  # soft glow
        self._draw_grid(painter, target, grid * 1.1, table)  # sharp points

    @staticmethod
    def _draw_grid(painter, target, grid, table):
        # This curve brightens quickly at first and then levels off, like film.
        shade = (255 * (1 - np.exp(-grid))).astype(np.uint8)
        pixels = table[shade]
        height, width = shade.shape
        image = QImage(
            pixels.data, width, height, width * 4, QImage.Format.Format_ARGB32_Premultiplied
        )
        painter.drawImage(target, image, QRectF(0, 0, width, height), Qt.ImageConversionFlag.AutoColor)
