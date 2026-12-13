"""Local transforms for the Gravity Tool's one-second, pose-driven clip."""
from math import sin, cos, radians
import numpy as np
from model import center, jaws


def move(x, y, z):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def turn(a):
    c, s = cos(a), sin(a)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])


def pose(t):
    origin = move(0, center, 0)
    back = move(0, -center, 0)
    # The ring moves first, then the claws open around their hinge pins.
    collar = turn(radians(-16) * (1 - (1-t)**1.5))
    light = min(1, t * 1.3)
    frames = {
        'gt_collar': origin @ collar @ back,
        'gt_gauge': move(0, 0, -.043*light),
        'gt_coil': origin @ np.diag([1+.17*light, 1+.17*light, 1, 1]) @ back
    }
    a = radians(16)*t
    c, s = cos(a), sin(a)
    pivot = move(.404, 0, .771)
    pitch = np.array([[c,0,s,0],[0,1,0,0],[-s,0,c,0],[0,0,0,1]])
    for i, angle in enumerate(jaws):
        jaw = origin @ collar @ turn(angle) @ pivot @ pitch @ move(-.404,0,-.771)
        frames[f'gt_jaw{i}'] = jaw @ turn(-angle) @ back
        frames[f'gt_lamp{i}'] = jaw @ move(.036*light,0,0) @ turn(-angle) @ back
    return frames
