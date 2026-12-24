"""Relative velocity and co-rotating views from SU2 8.6.0 grid velocities and moved coordinates.

ROTATING_FRAME keeps the mesh fixed and Velocity absolute, with Grid_Velocity = Omega x r.
RIGID_MOTION moves the coordinates. Every quantity comes from the file in its own units.
"""
import numpy as np
from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy

TOLERANCE = 1e-4


def _vector(grid, name, required=True):
    array = grid.GetPointData().GetArray(name)
    if array is None:
        if required:
            hint = ' Add GRID_VELOCITY to VOLUME_OUTPUT and run again.' if name == 'Grid_Velocity' else ''
            raise ValueError(f'The solution has no {name} vector.{hint}')
        return None
    values = vtk_to_numpy(array).astype(float)
    if values.ndim != 2 or values.shape[1] not in (2, 3) or not np.isfinite(values).all():
        raise ValueError(f'Invalid {name} vector.')
    return np.column_stack([values, np.zeros(len(values))]) if values.shape[1] == 2 else values


def _add(grid, name, values):
    data = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
    data.SetName(name)
    for i, axis in enumerate('XYZ'):
        data.SetComponentName(i, axis)
    grid.GetPointData().AddArray(data)


def rotation_rate(points, velocity):
    """Omega and the velocity at the coordinate origin of a rigid velocity field."""
    centre = points.mean(axis=0)
    r = points - centre
    size = float(np.ptp(points, axis=0).max())
    planar = np.ptp(points[:, 2]) <= 1e-12 * size and not np.abs(velocity[:, 2]).any()
    mean = velocity.mean(axis=0)
    # Normal equations of v - mean = Omega x r
    matrix = np.eye(3) * (r * r).sum() - r.T @ r
    omega = np.linalg.lstsq(matrix, np.cross(r, velocity - mean).sum(axis=0), rcond=1e-12)[0]
    if planar:
        omega[:2] = 0
    error = np.abs(mean + np.cross(omega, r) - velocity).max()
    scale = np.abs(velocity).max()
    if scale and error > TOLERANCE * scale:
        raise ValueError('Grid_Velocity is not one rigid rotation. Check for deformation or several moving zones.')
    return omega, mean - np.cross(omega, centre)


def check_rate(omega, configured):
    """Compare the rotation axis with ROTATION_RATE. The file's own scaling stays unknown."""
    configured = np.asarray(configured, dtype=float)
    a, b = np.linalg.norm(omega), np.linalg.norm(configured)
    if not a or not b:
        if a or b:
            raise ValueError('ROTATION_RATE and Grid_Velocity disagree: only one of them rotates.')
        return
    if np.linalg.norm(omega / a - configured / b) > 1e-3:
        raise ValueError('Grid_Velocity rotates about another axis than ROTATION_RATE.')


def relative(grid, configured=None):
    """Copy of grid with 'Relative velocity' = Velocity - Grid_Velocity."""
    velocity, moving = _vector(grid, 'Velocity'), _vector(grid, 'Grid_Velocity')
    points = vtk_to_numpy(grid.GetPoints().GetData()).astype(float)
    omega, origin = rotation_rate(points, moving)
    if configured is not None:
        check_rate(omega, configured)
    out = grid.NewInstance()
    out.ShallowCopy(grid)
    _add(out, 'Relative velocity', velocity - moving)
    return out, dict(rotation_rate=omega.tolist(), origin_velocity=origin.tolist())


def rigid(reference, moved):
    """Rotation matrix and translation with moved = R reference + t."""
    a, b = np.asarray(reference, float), np.asarray(moved, float)
    if a.shape != b.shape:
        raise ValueError('The moved frame has another point count.')
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    u, s, vt = np.linalg.svd((a - ca).T @ (b - cb))
    if s[1] <= 1e-12 * s[0]:
        raise ValueError('The mesh does not define a unique rotation.')
    flip = np.diag([1, 1, np.sign(np.linalg.det(vt.T @ u.T))])
    turn = vt.T @ flip @ u.T
    shift = cb - turn @ ca
    size = np.ptp(a, axis=0).max()
    if np.abs(a @ turn.T + shift - b).max() > 1e-5 * size:
        raise ValueError('The mesh deforms between frames, so no single rotating frame exists.')
    return turn, shift


def step_rotation(rate, dt, steps):
    """SU2's Rigid_Rotation applies Rz Ry Rx of one step repeatedly, not one combined angle."""
    x, y, z = np.asarray(rate, float) * dt
    cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    once = (np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
            @ np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]))
    return np.linalg.matrix_power(once, int(steps))


def corotating(grid, reference, with_relative=True):
    """The frame on the unmoved mesh, with every vector turned into the rotating axes.

    Limiters hold one independent value per solver axis. They are not vectors and stay as written.
    """
    a = vtk_to_numpy(reference.GetPoints().GetData())
    turn, shift = rigid(a, vtk_to_numpy(grid.GetPoints().GetData()))
    out = grid.NewInstance()
    out.ShallowCopy(grid)
    out.SetPoints(reference.GetPoints())
    data = grid.GetPointData()
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)
        # Displacement measures motion from the reference mesh and has no meaning here.
        if array is None or array.GetNumberOfComponents() not in (2, 3) or array.GetName() == 'Displacement':
            continue
        if array.GetName().startswith('Limiter'):
            continue
        if array.GetNumberOfComponents() == 2 and abs(turn[2, 2] - 1) > 1e-9:
            raise ValueError(f'{array.GetName()} has two components but the rotation leaves the plane.')
        turned = _vector(grid, array.GetName()) @ turn
        _add(out, array.GetName(), turned)
        # Moving frames also carry the components as scalars. Keep them equal to the vector.
        for axis, values in zip('xyz', turned.T):
            name = f'{array.GetName()}_{axis}'
            if data.HasArray(name):
                scalar = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
                scalar.SetName(name)
                out.GetPointData().AddArray(scalar)
    if data.GetArray('Displacement') is not None:
        for name in ('Displacement', *(f'Displacement_{axis}' for axis in 'xyz')):
            out.GetPointData().RemoveArray(name)
    velocity, moving = (_vector(grid, name, False) if with_relative else None for name in ('Velocity', 'Grid_Velocity'))
    if velocity is not None and moving is not None:
        _add(out, 'Relative velocity', (velocity - moving) @ turn)
    return out, dict(rotation=turn.tolist(), translation=shift.tolist())


class CommonFrame:
    """Puts the zones of one frame after another on the unmoved mesh, with one rotation for all zones."""

    def __init__(self):
        self.turn, self.moved = None, False

    def restart(self):
        """Call before the first zone of each frame."""
        self.turn = None

    def view(self, grid, reference, moving):
        if not moving:
            raise ValueError('The co-rotating view needs a solution loaded with moving geometry, as RIGID_MOTION '
                             'writes it. This solution has no mesh motion.')
        if grid.GetPointData().HasArray('Displacement'):
            raise ValueError('The mesh moves by a structural Displacement, so no single rotating frame exists.')
        out, info = corotating(grid, reference, False)
        turn, shift = np.array(info['rotation']), np.array(info['translation'])
        box = np.array(reference.GetBounds()).reshape(3, 2)
        corners = np.array(np.meshgrid(*box)).reshape(3, -1).T
        size = np.ptp(box, axis=1).max()
        if self.turn is None:
            self.turn = turn, shift
        else:
            first, start = self.turn
            if np.abs(corners @ (turn - first).T + shift - start).max() > 2e-5 * size:
                raise ValueError('The zones turn differently, so no single rotating frame exists.')
        self.moved |= bool(np.abs(corners @ turn.T + shift - corners).max() > 2e-6 * size)
        return out
