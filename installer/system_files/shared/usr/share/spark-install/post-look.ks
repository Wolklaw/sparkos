# The look hand-off (Spark Install, Task 7). Included by the kickstart (Task 8).
# The window's look choice is written to /run/spark-install/appearance.json by the backend
# (set_look). The first %post copies it into the target, where the second one installs it as the
# system default (/etc/spark/appearance.json) and as the new user's own file. Missing files mean
# no choice was made; the image defaults stay. A failure here never stops the install.

%post --nochroot
if [ -f /run/spark-install/appearance.json ]; then
    install -D -m 0644 /run/spark-install/appearance.json "$ANA_INSTALL_PATH/tmp/spark-appearance.json" || true
fi
%end

%post
if [ -f /tmp/spark-appearance.json ]; then
    python3 - <<'PY' || echo "spark-install: the look could not be copied into the system" >&2
import json
import os
import pwd

SRC = "/tmp/spark-appearance.json"
KEYS = ("theme", "glitch")


def merged(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def write(path, values, owner=None):
    data = merged(path)
    data.update(values)
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.chmod(tmp, 0o644)
    if owner is not None:
        os.chown(tmp, owner[0], owner[1])
    os.replace(tmp, path)


with open(SRC, encoding="utf-8") as f:
    run = json.load(f)
values = {k: run[k] for k in KEYS if k in run}
write("/etc/spark/appearance.json", values)
try:
    user = pwd.getpwuid(1000)
except KeyError:
    user = None
if user is not None:
    home = user.pw_dir
    config = os.path.join(home, ".config")
    spark = os.path.join(config, "spark")
    for folder in (config, spark):
        if not os.path.isdir(folder):
            os.mkdir(folder)
            os.chown(folder, user.pw_uid, user.pw_gid)
    write(os.path.join(spark, "appearance.json"), values, owner=(user.pw_uid, user.pw_gid))
PY
    rm -f /tmp/spark-appearance.json
fi
%end
