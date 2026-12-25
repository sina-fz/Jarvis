"""Paints the glowing pieces of the orb once, so orb.py only has to spin them."""

import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient

SIZE = 260  # window size in pixels
RING = 88  # radius of the big broken ring

# Each palette goes from dim embers, to the main color, to white-hot.
PALETTES = {
    "gold": ((150, 40, 5), (255, 135, 25), (255, 235, 140)),
    "green": ((0, 90, 60), (40, 230, 150), (215, 255, 230)),
    "purple": ((70, 20, 160), (165, 95, 255), (240, 220, 255)),
    "blue": ((0, 60, 160), (40, 165, 255), (215, 245, 255)),
}


@dataclass
class Style:
    """One version of the orb's look."""

    loops: int  # threads tangled in the core
    heat: tuple  # coolest and hottest thread, 0 to 1
    alpha: int  # how solid each thread is, 0 to 255
    width: tuple  # thinnest and thickest thread
    size: tuple  # largest thread, across and down
    core_glow: float
    fragments: int  # pieces in the big ring (clusters of pieces if lopsided)
    clumping: tuple  # (minimum fill, sharpness): how patchy the ring is
    clouds: bool = False
    dotted: bool = False  # break the lines into glowing specks
    lopsided: bool = False  # uneven ring, off-center trails and core


STYLES = {
    "Molten": Style(20, (0.35, 0.85), 105, (0.5, 1.1), (27, 19), 0.9, 1900, (0.1, 1.5)),
    "Blazing": Style(34, (0.45, 1.0), 125, (0.6, 1.5), (23, 15), 1.0, 1500, (0.25, 1.0)),
    "Threads": Style(20, (0.3, 0.75), 80, (0.5, 1.1), (27, 19), 0.4, 1900, (0.1, 1.5)),
    "Cloudy": Style(20, (0.35, 0.85), 105, (0.5, 1.1), (27, 19), 0.9, 1900, (0.1, 1.5), clouds=True),
    "Dotted": Style(20, (0.35, 0.85), 105, (0.5, 1.1), (27, 19), 0.9, 3000, (0.06, 1.8), dotted=True),
    "Wild": Style(
        26, (0.35, 0.9), 105, (0.5, 1.2), (20, 9), 0.9, 190, (0, 1), dotted=True, lopsided=True
    ),
}
ALIVE = "Alive"  # drawn dot by dot in orb_alive.py instead of painted here
LOOKS = (ALIVE, *STYLES)
DEFAULT_LOOK = ALIVE


def heat_color(palette, heat, alpha=255):
    """Pick a color from a palette: heat 0 is dim, 0.5 is main, 1 is white-hot."""
    dim, main, hot = PALETTES[palette]
    start, end, amount = (dim, main, heat * 2) if heat < 0.5 else (main, hot, heat * 2 - 1)
    return QColor(*(int(a + (b - a) * amount) for a, b in zip(start, end)), int(alpha))


def polar(angle, radius):
    return QPointF(math.cos(angle) * radius, math.sin(angle) * radius)


def make_backdrop(scale):
    return _paint(_backdrop, "gold", scale, None, glow=0)


def make_layers(palette, scale, style):
    """Paint every piece in one color. The fixed seeds keep shapes identical across colors."""
    layers = {
        "ring": _paint(_ring, palette, scale, style, glow=0.6 if style.lopsided else 1.0),
        "swirl": _paint(_swirl, palette, scale, style),
        "streaks": _paint(_streaks, palette, scale, style),
        "core": _paint(_core, palette, scale, style, glow=style.core_glow),
    }
    if style.clouds:
        layers["clouds"] = _paint(_clouds, palette, scale, style, glow=0)
    return layers


def _paint(draw, palette, scale, style, glow=1.0):
    pixmap = QPixmap(round(SIZE * scale), round(SIZE * scale))
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    # "Plus" adds light on top of light, so crowded areas get brighter.
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    painter.save()
    painter.translate(SIZE / 2, SIZE / 2)
    draw(painter, palette, random.Random(7), style)
    painter.restore()
    painter.end()
    if not glow:
        return pixmap

    # Shrinking a picture and stretching it back blurs it, which makes the glow.
    result = QPixmap(pixmap)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    for shrink, strength in ((4, 0.7), (12, 0.8)):
        small = pixmap.scaledToWidth(
            pixmap.width() // shrink, Qt.TransformationMode.SmoothTransformation
        )
        painter.setOpacity(strength * glow)
        painter.drawPixmap(QRectF(0, 0, SIZE, SIZE), small, QRectF(small.rect()))
    painter.end()
    return result


def _backdrop(painter, palette, rng, style):
    # Dark smoky glass, so the glow is visible on light windows too.
    glass = QRadialGradient(QPointF(0, 0), SIZE / 2)
    glass.setColorAt(0.0, QColor(8, 5, 4, 240))
    glass.setColorAt(0.72, QColor(8, 5, 4, 225))
    glass.setColorAt(1.0, QColor(8, 5, 4, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glass)
    painter.drawEllipse(QPointF(0, 0), SIZE / 2, SIZE / 2)


def _fragments(painter, palette, rng, style, count, radius, spread, brightness):
    """Scatter short broken dashes around a circle, bunched into clumps."""
    fill, sharpness = style.clumping
    for _ in range(count):
        angle = rng.uniform(0, math.tau)
        clump = 0.5 + 0.3 * math.sin(angle * 2 + 0.6) + 0.2 * math.sin(angle * 7 + 2)
        if rng.random() > fill + (1 - fill) * clump**sharpness:
            continue
        r = rng.gauss(radius, spread * (0.5 + clump))
        heat = min(1.0, rng.random() ** 2 * 1.2)
        painter.setPen(
            QPen(heat_color(palette, heat, rng.uniform(70, 230) * brightness), rng.uniform(0.5, 1.4))
        )
        length = rng.uniform(0.5, 5)
        if rng.random() < 0.8:  # most dashes follow the circle, a few point outward
            painter.drawLine(polar(angle, r), polar(angle + length / r, r + rng.uniform(-1, 1)))
        else:
            painter.drawLine(polar(angle, r), polar(angle, r + length))


def _specks(painter, palette, rng, points, spread, alpha):
    """Scatter uneven glowing specks along a path instead of drawing it as a line."""
    for point in points:
        if rng.random() < 0.3:  # gaps
            continue
        x, y = point.x() + rng.gauss(0, spread), point.y() + rng.gauss(0, spread)
        heat = 0.25 + 0.75 * rng.random() ** 2
        size = 0.5 + 1.5 * rng.random() ** 3  # mostly tiny, a few big ones
        pen = QPen(heat_color(palette, heat, alpha * rng.uniform(0.4, 1.0)), size)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        # Slightly stretched sideways, like the glitchy bits of a hologram
        painter.drawLine(QPointF(x, y), QPointF(x + rng.uniform(0.1, 1.6), y))


def _dotted_ring(painter, palette, rng, style):
    _fragments(painter, palette, rng, style, style.fragments, RING, 4.5, 0.6)
    _fragments(painter, palette, rng, style, 500, RING - 14, 7, 0.6)

    # The two wobbly threads, as specks
    for radius, wobble in ((RING - 8, 3.0), (RING + 3, 1.5)):
        angles = [math.tau * i / 420 for i in range(420)]
        path = [polar(a, radius + wobble * math.sin(a * 13) * math.sin(a * 3)) for a in angles]
        _specks(painter, palette, rng, path, 0.5, 230)

    # Scaffolding: spokes joined by an outer edge, all made of specks
    for start, end, count, reach in ((1.9, 3.1, 12, 24), (4.5, 4.95, 5, 26)):
        for i in range(count):
            angle = start + (end - start) * i / (count - 1)
            tip = reach * rng.uniform(0.6, 1.0)
            path = [polar(angle, RING + 2 + d * 1.3) for d in range(int(tip / 1.3))]
            _specks(painter, palette, rng, path, 0.3, 230)
        edge = [polar(start + (end - start) * i / 90, RING + reach * 0.8) for i in range(90)]
        _specks(painter, palette, rng, edge[:: 2 if count > 5 else 4], 0.5, 200)


def _ring(painter, palette, rng, style):
    if style.lopsided:
        _wild_ring(painter, palette, rng, style)
        return
    if style.dotted:
        _dotted_ring(painter, palette, rng, style)
        return
    _fragments(painter, palette, rng, style, style.fragments, RING, 4.5, 0.85)
    _fragments(painter, palette, rng, style, 350, RING - 14, 6, 0.6)

    # Two wobbly threads running through the ring
    for radius, wobble in ((RING - 7, 2.0), (RING + 3, 1.2)):
        for i in range(240):
            if rng.random() < 0.2:
                continue
            a, b = math.tau * i / 240, math.tau * (i + 1) / 240
            ra = radius + wobble * math.sin(a * 13) * math.sin(a * 3)
            rb = radius + wobble * math.sin(b * 13) * math.sin(b * 3)
            painter.setPen(QPen(heat_color(palette, rng.uniform(0.3, 0.8), 150), 0.9))
            painter.drawLine(polar(a, ra), polar(b, rb))

    # Broken scaffolding sticking out of one side, and a small piece at the top
    for start, end, count, reach in ((1.9, 3.1, 12, 20), (4.5, 4.95, 5, 24)):
        tips = []
        for i in range(count):
            angle = start + (end - start) * i / (count - 1)
            tip = RING + reach * rng.uniform(0.65, 1.0)
            tips.append(polar(angle, tip))
            r = RING + 2
            while r < tip:
                dash = rng.uniform(2, 6)
                painter.setPen(QPen(heat_color(palette, rng.uniform(0.3, 0.9), 190), 0.9))
                painter.drawLine(polar(angle, r), polar(angle, min(tip, r + dash)))
                r += dash + rng.uniform(0.5, 2)
        painter.setPen(QPen(heat_color(palette, 0.5, 130), 0.8, Qt.PenStyle.DashLine))
        painter.drawPolyline(QPolygonF(tips))


def _swirl(painter, palette, rng, style):
    if style.lopsided:
        _wild_swirl(painter, palette, rng)
        return
    _fragments(painter, palette, rng, style, 420, 50, 5, 0.65)
    # Bundles of thin off-center arcs look like long-exposure light trails.
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for x, y, radius, start, sweep in ((8, 4, 54, 130, 120), (-4, 6, 42, 20, 130), (5, -5, 34, 250, 140)):
        for _ in range(12):
            r = radius + rng.gauss(0, 1.6)
            if style.dotted:
                begin = math.radians(start + rng.uniform(-14, 14))
                length = math.radians(sweep * rng.uniform(0.6, 1.0))
                # Qt draws arcs counter-clockwise, so subtract to match its direction.
                path = [QPointF(x, y) + polar(-begin - length * i / 45, r) for i in range(45)]
                _specks(painter, palette, rng, path, 0.9, 170)
                continue
            box = QRectF(x - r, y - r, r * 2, r * 2)
            painter.setPen(QPen(heat_color(palette, rng.uniform(0.2, 0.7), 85), 0.9))
            painter.drawArc(
                box, int((start + rng.uniform(-14, 14)) * 16), int(sweep * rng.uniform(0.6, 1.0) * 16)
            )


def _streaks(painter, palette, rng, style):
    # Horizontal scan lines, busiest near the middle
    for _ in range(130):
        y = rng.gauss(0, 22)
        half_width = math.sqrt(max(0, 68**2 - y**2))
        x = rng.uniform(-half_width, half_width)
        length = min(rng.expovariate(1 / 12), half_width - x)
        painter.setPen(QPen(heat_color(palette, rng.uniform(0.1, 0.7), rng.uniform(40, 150)), 0.7))
        painter.drawLine(QPointF(x, y), QPointF(x + length, y))


def _core(painter, palette, rng, style):
    # A hot tangle of loops
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if style.lopsided:
        _wild_core(painter, palette, rng, style)
        return
    for _ in range(style.loops):
        painter.save()
        painter.rotate(rng.uniform(0, 360))
        color = heat_color(palette, rng.uniform(*style.heat), style.alpha)
        painter.setPen(QPen(color, rng.uniform(*style.width)))
        center = QPointF(rng.gauss(0, 3), rng.gauss(0, 3))
        painter.drawEllipse(center, rng.uniform(10, style.size[0]), rng.uniform(5, style.size[1]))
        painter.restore()


def _clouds(painter, palette, rng, style):
    # Faint soft blobs overlapping each other blend into a cloud.
    painter.setPen(Qt.PenStyle.NoPen)
    for _ in range(26):
        radius = rng.uniform(22, 42)
        center = polar(rng.uniform(0, math.tau), rng.uniform(35, SIZE / 2 - radius))
        puff = QRadialGradient(center, radius)
        puff.setColorAt(0.0, heat_color(palette, 0.5, 60))
        puff.setColorAt(0.5, heat_color(palette, 0.4, 26))
        puff.setColorAt(1.0, heat_color(palette, 0.3, 0))
        painter.setBrush(puff)
        painter.drawEllipse(center, radius, radius)


# The "Wild" look. Angles run clockwise from the right: 1.6 is the bottom, 3.1 the left.

# (angle, width, strength) of the places where the ring is thick. It is thin elsewhere.
THICK_SPOTS = ((0.75, 0.40, 1.0), (1.6, 0.35, 0.5), (3.0, 0.30, 0.45), (3.95, 0.45, 1.0), (4.8, 0.25, 0.5))


def _thickness(angle):
    total = 0.10
    for spot, width, strength in THICK_SPOTS:
        gap = (angle - spot + math.pi) % math.tau - math.pi  # shortest way around
        total += strength * math.exp(-((gap / width) ** 2))
    return min(1.0, total)


def _bent_radius(angle):
    """The ring is a dented circle, not a perfect one."""
    return RING - 2 + 4 * math.sin(angle + 2.2) + 3 * math.sin(angle * 2 + 1) + math.sin(angle * 5)


def _cluster(painter, palette, rng, center, spread, tilt, brightness=1.0):
    """A handful of short slashes that all lean roughly the same way."""
    for _ in range(3 + int(rng.expovariate(1 / 12))):
        start = center + QPointF(rng.gauss(0, spread), rng.gauss(0, spread * 0.6))
        heat = 0.1 + 0.85 * rng.random() ** 3
        alpha = rng.uniform(80, 230) * brightness
        painter.setPen(QPen(heat_color(palette, heat, alpha), 0.5 + 1.1 * rng.random() ** 2))
        painter.drawLine(start, start + polar(tilt + rng.gauss(0, 0.25), rng.uniform(0.5, 5)))


def _arc_path(x, y, radius, start, end, squash=1.0, steps=70):
    angles = (start + (end - start) * i / steps for i in range(steps + 1))
    return [QPointF(x + math.cos(a) * radius, y + math.sin(a) * radius * squash) for a in angles]


def _wild_ring(painter, palette, rng, style):
    placed = 0
    while placed < style.fragments:
        angle = rng.uniform(0, math.tau)
        thickness = _thickness(angle)
        if rng.random() > thickness:
            continue
        placed += 1
        center = polar(angle, _bent_radius(angle) + rng.gauss(0, 2 + 6 * thickness))
        tilt = angle + math.pi / 2 if rng.random() < 0.75 else rng.choice((0.0, angle))
        _cluster(painter, palette, rng, center, 4.5, tilt, 0.55)

    # Wavy threads, but only along parts of the ring
    for start, end, offset, wobble in ((1.8, 3.8, -9, 3.5), (5.7, 7.0, 0, 2.5), (3.2, 4.7, 13, 1.0)):
        path = []
        for i in range(170):
            a = start + (end - start) * i / 170
            wave = wobble * math.sin(a * 17) * math.sin(a * 5 + 1)
            path.append(polar(a, _bent_radius(a) + offset + wave))
        _specks(painter, palette, rng, path, 0.4, 240)

    # Collapsing scaffolding at the lower left: uneven spokes with bits of crossbar
    angle = 1.75
    while angle < 3.2:
        reach = rng.uniform(9, 30)
        base = _bent_radius(angle)
        lean = rng.gauss(0, 0.03)
        path = [polar(angle + lean * d / reach, base + d) for d in range(int(reach))]
        _specks(painter, palette, rng, path + path, 0.3, 230)
        step = rng.uniform(0.06, 0.2)
        if rng.random() < 0.7:
            bar = [polar(angle + step * i / 12, base + reach * 0.85) for i in range(12)]
            _specks(painter, palette, rng, bar, 0.3, 220)
        angle += step

    # Plumes shooting out of the top
    for angle, reach in ((4.52, 30), (4.70, 34), (4.76, 28), (4.93, 22)):
        for _ in range(3):
            tip = reach * rng.uniform(0.6, 1.0)
            path = [polar(angle, RING - 6 + d) for d in range(int(tip))]
            _specks(painter, palette, rng, path, 1.0, 170)


def _wild_swirl(painter, palette, rng):
    trails = (
        # (path, number of strands, how far apart they spread)
        (_arc_path(12, 0, 56, 1.45, 3.95), 11, 2.2),  # long sweep down the left side
        (_arc_path(6, 2, 45, 3.9, 5.7, squash=0.9), 9, 3.0),  # over the top
        (_arc_path(6, 30, 58, 3.55, 4.75, squash=0.95), 9, 1.8),  # crosses into the core
        (_arc_path(9, -2, 24, 4.6, 6.9), 7, 1.6),  # small hook beside the core
    )
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for path, strands, spread in trails:
        for _ in range(strands):
            shift = QPointF(rng.gauss(0, spread), rng.gauss(0, spread))
            first = rng.randrange(0, 18)
            last = len(path) - rng.randrange(0, 18)
            strand = [point + shift for point in path[first:last]]
            painter.setPen(QPen(heat_color(palette, rng.uniform(0.2, 0.6), 60), 0.8))
            painter.drawPolyline(QPolygonF(strand))
            _specks(painter, palette, rng, strand[::3], 1.2, 150)

    # A beam to the right of the core, and a fan of rays below it
    for _ in range(9):
        y, length = 5 + rng.gauss(0, 2), rng.uniform(25, 62)
        _specks(painter, palette, rng, [QPointF(x, y) for x in range(6, int(length))], 0.5, 170)
    for _ in range(8):
        angle = rng.uniform(0.2, 0.75)
        path = [polar(angle, d) for d in range(rng.randrange(20, 38), rng.randrange(45, 68))]
        _specks(painter, palette, rng, path, 0.4, 150)

    # Loose debris, mostly on the upper left and right
    for _ in range(46):
        center = polar(rng.choice((3.7, 5.9, 0.6)) + rng.gauss(0, 0.5), rng.uniform(28, 74))
        _cluster(painter, palette, rng, center, 4, rng.choice((0.0, 0.0, 1.57)), 0.55)


def _wild_core(painter, palette, rng, style):
    # Loops strung along a hook shape, so the center is a flame and not a ball
    hook = _arc_path(4, 0, 13, 2.2, 5.4, squash=1.2, steps=style.loops - 1)
    for i, point in enumerate(hook):
        painter.save()
        painter.translate(point * 0.8 + QPointF(rng.gauss(0, 2), rng.gauss(0, 2)))
        painter.rotate(rng.gauss(-50 + i * 5, 25))
        color = heat_color(palette, rng.uniform(*style.heat), style.alpha)
        painter.setPen(QPen(color, rng.uniform(*style.width)))
        painter.drawEllipse(
            QPointF(0, 0), rng.uniform(6, style.size[0]), rng.uniform(3, style.size[1])
        )
        painter.restore()
