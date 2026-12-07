"""Small, dependency-free transform math used by adapters and validators.

Conventions:

* Vectors are ``(x, y, z)`` tuples of floats.
* Quaternions are ``(w, x, y, z)`` and are returned normalized with ``w >= 0``.
* A 3x3 basis is given as three column vectors: the images of the X, Y and Z axes.
"""

from __future__ import annotations

import math

Vec3 = tuple[float, float, float]
Quat = tuple[float, float, float, float]

IDENTITY_QUAT: Quat = (1.0, 0.0, 0.0, 0.0)
UNIT_SCALE: Vec3 = (1.0, 1.0, 1.0)
ZERO_VEC: Vec3 = (0.0, 0.0, 0.0)

_AXES: dict[str, Vec3] = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length(a: Vec3) -> float:
    return math.sqrt(_dot(a, a))


def normalize_quat(q: Quat) -> Quat:
    """Return ``q`` normalized, with a non-negative ``w`` (``q`` and ``-q`` are equal)."""
    n = math.sqrt(sum(c * c for c in q))
    if n == 0.0:
        return IDENTITY_QUAT
    w, x, y, z = (c / n for c in q)
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    return (w, x, y, z)


def quat_multiply(a: Quat, b: Quat) -> Quat:
    """Hamilton product ``a * b`` (apply ``b`` first, then ``a``)."""
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quat_from_axis_angle(axis: Vec3, degrees: float) -> Quat:
    half = math.radians(degrees) / 2.0
    s = math.sin(half)
    length = _length(axis) or 1.0
    return (math.cos(half), axis[0] / length * s, axis[1] / length * s, axis[2] / length * s)


def euler_degrees_to_quat(angles: Vec3, order: str = "xyz") -> Quat:
    """Convert Euler angles in degrees to a quaternion.

    ``order`` names the axes in the order they are applied, as in common DCC
    rotate orders: ``"xyz"`` rotates about X first, then Y, then Z.
    """
    order = order.lower()
    if sorted(order) != ["x", "y", "z"]:
        raise ValueError(f"Invalid rotation order: {order!r}")
    by_axis = dict(zip("xyz", angles, strict=True))
    q = IDENTITY_QUAT
    for axis in order:
        q = quat_multiply(quat_from_axis_angle(_AXES[axis], by_axis[axis]), q)
    return normalize_quat(q)


def rotate_vector(q: Quat, v: Vec3) -> Vec3:
    """Rotate ``v`` by the unit quaternion ``q``."""
    w, x, y, z = q
    u: Vec3 = (x, y, z)
    t = _cross(u, v)
    t = (2.0 * t[0], 2.0 * t[1], 2.0 * t[2])
    c = _cross(u, t)
    return (v[0] + w * t[0] + c[0], v[1] + w * t[1] + c[1], v[2] + w * t[2] + c[2])


def quat_from_rotation_matrix(m: tuple[Vec3, Vec3, Vec3]) -> Quat:
    """Quaternion from a row-indexed rotation matrix ``m[row][col]``."""
    (m00, m01, m02), (m10, m11, m12), (m20, m21, m22) = m
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        q = (0.25 * s, (m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s)
    elif m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        q = ((m21 - m12) / s, 0.25 * s, (m01 + m10) / s, (m02 + m20) / s)
    elif m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        q = ((m02 - m20) / s, (m01 + m10) / s, 0.25 * s, (m12 + m21) / s)
    else:
        s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
        q = ((m10 - m01) / s, (m02 + m20) / s, (m12 + m21) / s, 0.25 * s)
    return normalize_quat(q)


def decompose_basis(x_axis: Vec3, y_axis: Vec3, z_axis: Vec3) -> tuple[Quat, Vec3]:
    """Split a 3x3 basis (images of X, Y, Z) into rotation and scale.

    Shear is ignored. A mirrored basis (negative determinant) is reported as a negative
    X scale, which the frozen-transform rule treats as non-frozen.
    """
    sx, sy, sz = _length(x_axis), _length(y_axis), _length(z_axis)
    if min(sx, sy, sz) == 0.0:
        return IDENTITY_QUAT, (sx, sy, sz)
    if _dot(x_axis, _cross(y_axis, z_axis)) < 0.0:
        sx = -sx
    cx = (x_axis[0] / sx, x_axis[1] / sx, x_axis[2] / sx)
    cy = (y_axis[0] / sy, y_axis[1] / sy, y_axis[2] / sy)
    cz = (z_axis[0] / sz, z_axis[1] / sz, z_axis[2] / sz)
    rows = ((cx[0], cy[0], cz[0]), (cx[1], cy[1], cz[1]), (cx[2], cy[2], cz[2]))
    return quat_from_rotation_matrix(rows), (sx, sy, sz)


def rotation_angle_degrees(q: Quat) -> float:
    """Angle of the rotation represented by ``q``, in degrees (0..180)."""
    w = min(1.0, abs(normalize_quat(q)[0]))
    return math.degrees(2.0 * math.acos(w))


def is_identity_rotation(q: Quat, tolerance: float) -> bool:
    w, x, y, z = normalize_quat(q)
    return max(abs(w - 1.0), abs(x), abs(y), abs(z)) <= tolerance


def is_unit_scale(scale: Vec3, tolerance: float) -> bool:
    return all(abs(component - 1.0) <= tolerance for component in scale)
