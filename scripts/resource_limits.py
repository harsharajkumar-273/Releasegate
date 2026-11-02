"""Run a helper tool under hard resource limits without preexec_fn (unsafe with threads).

The tool is re-executed by a tiny Python launcher after the limits are set. Limits cover CPU
seconds, file size written, open files and core dumps. Memory is not capped here because
Node/V8 reserves large address ranges; the worker's own timeouts and snapshot budgets apply.
"""
import sys

LAUNCHER = (
    'import os, resource, sys\n'
    'cpu, fsize, nofile = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])\n'
    'for name, value in (("RLIMIT_CPU", cpu), ("RLIMIT_FSIZE", fsize), ("RLIMIT_NOFILE", nofile), ("RLIMIT_CORE", 0)):\n'
    '    resource.setrlimit(getattr(resource, name), (value, value))\n'
    'os.execvp(sys.argv[4], sys.argv[4:])\n')


def limited(command, cpu=300, fsize=64 << 20, nofile=512):
    """Wrap an argv list so the tool starts with hard limits applied."""
    if not isinstance(command, (list, tuple)) or not command or not all(isinstance(part, str) for part in command):
        raise ValueError('Command must be a non-empty list of strings')
    return [sys.executable, '-I', '-c', LAUNCHER, str(cpu), str(fsize), str(nofile), *command]
