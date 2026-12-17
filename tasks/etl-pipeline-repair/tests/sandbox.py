"""Run agent-written code inside the verifier without trusting it.

The verifier runs as root in a fresh container. Agent code (an ETL package, a
patched library) is executed only through run_untrusted(), which:

* runs it as an unprivileged user (uid 1500) in its own session,
* gives it a minimal environment and a hard timeout,
* expects /tests to be mode 0700 so hidden inputs and reference code stay
  unreadable while it runs (test.sh sets this),
* kills every process owned by that user afterwards, so nothing it starts can
  outlive the call and touch the reward files.

Copied byte for byte into each task's tests/ directory (scripts/check.sh
enforces this).
"""

import os
import pwd
import signal
import subprocess
import time

SANDBOX_USER = "sandbox"
SANDBOX_UID = 1500


def ensure_sandbox_user():
    try:
        return pwd.getpwnam(SANDBOX_USER).pw_uid
    except KeyError:
        subprocess.run(
            ["useradd", "--no-create-home", "--uid", str(SANDBOX_UID),
             "--shell", "/usr/sbin/nologin", SANDBOX_USER],
            check=True,
        )
        return pwd.getpwnam(SANDBOX_USER).pw_uid


def _pids_owned_by(uid):
    pids = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/status") as fh:
                for line in fh:
                    if line.startswith("Uid:"):
                        if int(line.split()[1]) == uid:
                            pids.append(int(entry))
                        break
        except OSError:
            continue
    return pids


def kill_sandbox_processes():
    try:
        uid = pwd.getpwnam(SANDBOX_USER).pw_uid
    except KeyError:
        return 0
    killed = 0
    for _ in range(5):
        pids = _pids_owned_by(uid)
        if not pids:
            break
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
                killed += 1
            except OSError:
                pass
        time.sleep(0.2)
    return killed


def chown_tree(path, uid):
    for root, dirs, files in os.walk(path):
        os.chown(root, uid, uid)
        for name in dirs + files:
            os.chown(os.path.join(root, name), uid, uid, follow_symlinks=False)


def run_untrusted(argv, cwd, timeout, extra_env=None):
    """Run argv as the sandbox user. Returns a CompletedProcess-like object.

    stdout and stderr are captured as text; returncode is -9 on timeout.
    """
    uid = ensure_sandbox_user()
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": cwd,
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if extra_env:
        env.update(extra_env)
    try:
        proc = subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            user=uid,
            group=uid,
            extra_groups=[],
            start_new_session=True,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        proc = subprocess.CompletedProcess(
            argv, -9,
            stdout=(exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
            stderr="timeout after %ss" % timeout,
        )
    finally:
        kill_sandbox_processes()
    return proc
