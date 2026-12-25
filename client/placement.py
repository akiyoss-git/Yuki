"""Координаты оверлея в рабочей области ближайшего монитора."""
import ctypes
from ctypes import wintypes


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def work_area(point=None):
    user = ctypes.windll.user32
    if point is not None:
        nearest = user.MonitorFromPoint
        nearest.argtypes = [wintypes.POINT, wintypes.DWORD]
        nearest.restype = wintypes.HANDLE
        handle = nearest(wintypes.POINT(*point), 2)
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user.GetMonitorInfoW(wintypes.HANDLE(handle), ctypes.byref(info)):
            area = info.work
            return area.left, area.top, area.right, area.bottom
    area = wintypes.RECT()
    user.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)
    return area.left, area.top, area.right, area.bottom


def place(position, size, area):
    left, top, right, bottom = area
    width, height = size
    x, y = position if position is not None else (right - width - 10, bottom - height)
    return max(left, min(x, right - width)), max(top, min(y, bottom - height))
