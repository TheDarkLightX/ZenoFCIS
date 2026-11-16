"""The caller's machine policy, shared by the serial witness QA drivers."""
import os
import resource

# External definitions from this lane's brief, not algorithmic limits.
CPU = int(os.environ.get('ZAL_QA_CPU', '14'))  # caller-assigned CPU; stage-2 default retained
NICE = 19
ADDRESS_SPACE_BYTES = 12884901888
MIN_FREE_BYTES = 6 * 1024**3


def check_machine():
    if os.sched_getaffinity(0) != {CPU}:
        raise RuntimeError('wrong CPU affinity: expected the caller-assigned CPU')
    if os.nice(0) != NICE:
        raise RuntimeError('wrong scheduling priority: run at nice 19')
    if resource.getrlimit(resource.RLIMIT_AS)[0] != ADDRESS_SPACE_BYTES:
        raise RuntimeError('wrong address-space limit: run under the caller-specified prlimit')
    disk = os.statvfs('/')
    if disk.f_bavail * disk.f_frsize < MIN_FREE_BYTES:
        raise RuntimeError('disk below owner stop line')
