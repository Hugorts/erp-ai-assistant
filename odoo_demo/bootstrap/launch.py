"""Private container entry point: never expose the default Odoo admin."""

import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

os.umask(0o077)
data = Path("/var/lib/odoo")
marker = data / "erp_ready"
key = data / "reader.key"
config = Path("/tmp/odoo-demo.conf")
config.write_text(f"""[options]
admin_passwd = {secrets.token_urlsafe(48)}
db_host = /var/run/postgresql
db_name = erp_analyst19
db_user = odoo
dbfilter = ^erp_analyst19$
db_maxconn = 12
list_db = False
addons_path = /mnt/extra-addons
data_dir = /var/lib/odoo
max_cron_threads = 0
workers = 0
log_level = error
proxy_mode = False
""")
args = ["-c", str(config), "-d", "erp_analyst19"]
if sys.argv[1:] == ["init"]:
    # Secrets arrive over stdin, never Compose environment, build args or logs.
    credentials = json.load(sys.stdin)
    if set(credentials) != {"reader", "viewer"} or not all(
        re.fullmatch("[0-9a-f]{64}", s) for s in credentials.values()
    ):
        sys.exit("Invalid initialization.")
    if marker.is_file():
        if not secrets.compare_digest(key.read_text(), credentials["reader"]):
            sys.exit("This volume belongs to a different initialization.")
        print("Existing ERP demo retained.")
        sys.exit(0)
    key.write_text(credentials["reader"])
    Path("/tmp/viewer.key").write_text(credentials["viewer"])
    subprocess.run(
        [
            "odoo",
            *args,
            "-i",
            "erp_analyst_reader",
            "-u",
            "erp_analyst_reader",
            "--without-demo",
            "--no-http",
            "--stop-after-init",
        ],
        check=True,
        stdin=subprocess.DEVNULL,
    )
    subprocess.run(
        ["odoo", "shell", *args, "--no-http"],
        input=b"exec(compile(open('/opt/erp/seed.py').read(), '/opt/erp/seed.py', 'exec'))\n",
        check=True,
    )
    if not Path("/tmp/seed_complete").exists():
        sys.exit("Seed did not complete.")
    marker.write_text("1")
elif sys.argv[1:] == ["serve"] and marker.is_file() and key.is_file():
    os.execvp("odoo", ["odoo", *args])
else:
    sys.exit("Run manage.py start. This is not a generic Odoo server.")
