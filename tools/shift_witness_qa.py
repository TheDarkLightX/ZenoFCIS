#!/usr/bin/env python3
"""The caller's machine policy, shared by the serial witness QA drivers."""
import os
import resource
import subprocess
import sys
import tempfile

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


def run_serial(command):
    """Launch the acceptance child inside the host's assigned resources."""
    allowed = os.sched_getaffinity(0)
    setting = os.environ.get('ZAL_QA_CPU')
    if setting is None:
        cpu = min(allowed)
    elif setting.isascii() and setting.isdecimal() and int(setting) in allowed:
        cpu = int(setting)
    else:
        raise ValueError('ZAL_QA_CPU must name a CPU in the assigned affinity mask')
    os.sched_setaffinity(0, {cpu})
    os.setpriority(os.PRIO_PROCESS, 0, NICE)
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    if soft != resource.RLIM_INFINITY and soft < ADDRESS_SPACE_BYTES:
        raise ValueError('assigned address-space limit is below the serial driver requirement')
    resource.setrlimit(resource.RLIMIT_AS, (ADDRESS_SPACE_BYTES, hard))
    with tempfile.TemporaryDirectory(prefix='zal-dialogue-', dir=os.environ.get('TMPDIR')) as scratch:
        return subprocess.run(command, env={**os.environ, 'TMPDIR': os.path.abspath(scratch)}).returncode


if __name__ == '__main__':
    raise SystemExit(run_serial(sys.argv[1:]))
