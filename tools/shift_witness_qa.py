"""The caller's machine policy, shared by the serial witness QA drivers."""
import os
import resource

# External definitions from this lane's brief, not algorithmic limits.
NICE = 19
ADDRESS_SPACE_BYTES = 12884901888
MIN_FREE_BYTES = 6 * 1024**3


def check_machine():
    try:
        affinity = os.sched_getaffinity(0)
    except (AttributeError, OSError) as exc:
        raise RuntimeError('CPU affinity is unavailable') from exc
    setting = os.environ.get('ZAL_QA_CPU')
    if setting is None:
        if len(affinity) != 1:
            raise RuntimeError('wrong CPU affinity: the serial driver requires one assigned CPU')
    else:
        if not (setting.isascii() and setting.isdecimal()):
            raise RuntimeError('invalid ZAL_QA_CPU: expected a nonnegative CPU number')
        if affinity != {int(setting)}:
            raise RuntimeError('wrong CPU affinity: expected the caller-assigned CPU')
    if os.nice(0) != NICE:
        raise RuntimeError('wrong scheduling priority: run at nice 19')
    if resource.getrlimit(resource.RLIMIT_AS)[0] != ADDRESS_SPACE_BYTES:
        raise RuntimeError('wrong address-space limit: run under the caller-specified prlimit')
    disk = os.statvfs('/')
    if disk.f_bavail * disk.f_frsize < MIN_FREE_BYTES:
        raise RuntimeError('disk below owner stop line')
