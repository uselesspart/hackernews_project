"""Per-stage Python allocation peaks and process RSS (not native stage peaks)."""
import ctypes
import os
import time
import tracemalloc
from contextlib import contextmanager


def rss_bytes():
    if os.name == 'nt':
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('faults', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    'peak_working_set', 'working_set', 'peak_paged_pool', 'paged_pool',
                    'peak_nonpaged_pool', 'nonpaged_pool', 'pagefile', 'peak_pagefile')]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL('psapi', use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return counters.working_set
    elif os.path.exists('/proc/self/statm'):
        with open('/proc/self/statm', encoding='ascii') as handle:
            return int(handle.read().split()[1]) * os.sysconf('SC_PAGE_SIZE')
    return None


@contextmanager
def measure_stage(result, name):
    owned_trace = not tracemalloc.is_tracing()
    if owned_trace:
        tracemalloc.start()
    tracemalloc.reset_peak()
    initial, _ = tracemalloc.get_traced_memory()
    measurement = {'rss_start_bytes': rss_bytes()}
    started = time.perf_counter()
    try:
        yield
    finally:
        _, peak = tracemalloc.get_traced_memory()
        measurement.update(seconds=time.perf_counter() - started,
                           rss_end_bytes=rss_bytes(), python_peak_growth_bytes=max(0, peak - initial))
        result[name] = measurement
        if owned_trace:
            tracemalloc.stop()
