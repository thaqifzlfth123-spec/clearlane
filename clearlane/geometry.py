"""Small 2-D geometry helpers. Units are metres; x to the east, y to the south."""
import math


def point_in_poly(x, y, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


def in_rect(x, y, r):
    return r[0] <= x <= r[2] and r[1] <= y <= r[3]


def chaikin(pts, iterations=3):
    """Round the corners of a polyline, keeping its end points."""
    for _ in range(iterations):
        out = [pts[0]]
        for (x0, y0), (x1, y1) in zip(pts[:-1], pts[1:]):
            out.append((0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1))
            out.append((0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1))
        out.append(pts[-1])
        pts = out
    return pts


class Path:
    def __init__(self, name, pts, smooth=True):
        self.name = name
        pts = [tuple(p) for p in pts]
        self.pts = chaikin(pts) if smooth and len(pts) > 2 else pts
        self.cum = [0.0]
        for (x0, y0), (x1, y1) in zip(self.pts[:-1], self.pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(x1 - x0, y1 - y0))
        self.length = self.cum[-1]

    def at(self, s):
        """Position and heading (radians) at arc length s."""
        s = max(0.0, min(s, self.length))
        lo, hi = 0, len(self.cum) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.cum[mid] <= s:
                lo = mid
            else:
                hi = mid
        seg = self.cum[hi] - self.cum[lo] or 1e-9
        f = (s - self.cum[lo]) / seg
        (x0, y0), (x1, y1) = self.pts[lo], self.pts[hi]
        return x0 + f * (x1 - x0), y0 + f * (y1 - y0), math.atan2(y1 - y0, x1 - x0)

    def nearest_s(self, x, y):
        best, best_s = 1e18, 0.0
        for i, ((x0, y0), (x1, y1)) in enumerate(zip(self.pts[:-1], self.pts[1:])):
            dx, dy = x1 - x0, y1 - y0
            L2 = dx * dx + dy * dy or 1e-9
            f = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / L2))
            px, py = x0 + f * dx, y0 + f * dy
            d = (px - x) ** 2 + (py - y) ** 2
            if d < best:
                best, best_s = d, self.cum[i] + f * math.sqrt(L2)
        return best_s

    def crossings(self, a, b, direction):
        """Arc lengths where the path crosses segment a-b while moving along `direction`."""
        out = []
        for i, ((x0, y0), (x1, y1)) in enumerate(zip(self.pts[:-1], self.pts[1:])):
            hit = seg_intersect((x0, y0), (x1, y1), a, b)
            if hit is not None:
                dx, dy = x1 - x0, y1 - y0
                if dx * direction[0] + dy * direction[1] > 0:
                    out.append(self.cum[i] + hit * math.hypot(dx, dy))
        return out


def seg_intersect(p, p2, q, q2):
    """Fraction t along p->p2 where it meets q->q2, or None."""
    r = (p2[0] - p[0], p2[1] - p[1])
    s = (q2[0] - q[0], q2[1] - q[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-12:
        return None
    qp = (q[0] - p[0], q[1] - p[1])
    t = (qp[0] * s[1] - qp[1] * s[0]) / den
    u = (qp[0] * r[1] - qp[1] * r[0]) / den
    if 0 <= t <= 1 and 0 <= u <= 1:
        return t
    return None


def angle_diff(a, b):
    d = (a - b + math.pi) % (2 * math.pi) - math.pi
    return abs(d)
