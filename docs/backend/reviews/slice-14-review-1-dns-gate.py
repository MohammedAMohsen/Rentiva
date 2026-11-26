"""Run the unchanged strict audit/gate with a temporary positive PyPI DNS cache.

Only OS-resolved public PyPI addresses are cached. TLS hostnames, certificates,
requirements, dependency resolution and vulnerability checks remain unchanged.
No network/system/account configuration is written.
"""

import argparse
import hashlib
import importlib.util
import ipaddress
import json
import os
import socket
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
sys.path.insert(0, str(ROOT / "backend/scripts"))
import verify_backend

spec = importlib.util.spec_from_file_location(
    "slice14_independent_gate", ROOT / "docs/backend/reviews/slice-14-review-1-gate.py"
)
review_gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(review_gate)

TEMPLATE = """
import socket
import time
_original = socket.getaddrinfo
_addresses = ADDRESSES
_expires = time.monotonic() + 900
def _cached(host, port, *args, **kwargs):
    if host in _addresses and time.monotonic() < _expires:
        rows = []
        for address in _addresses[host]:
            try:
                rows.extend(_original(address, port, *args, **kwargs))
            except socket.gaierror:
                continue
        if rows:
            return rows
    return _original(host, port, *args, **kwargs)
socket.getaddrinfo = _cached
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--gate", action="store_true")
    parser.add_argument("--actor", default="independent reviewer /root/slice14_fresh_review")
    options = parser.parse_args()
    output = options.output.resolve()
    if output.exists():
        parser.error("Use a fresh output directory.")
    values, _ = verify_backend.local_connection()
    addresses = {}
    for host in ("pypi.org", "files.pythonhosted.org"):
        addresses[host] = sorted(
            {row[4][0] for row in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        )
        if not addresses[host] or not all(
            ipaddress.ip_address(address).is_global for address in addresses[host]
        ):
            raise RuntimeError("Only freshly OS-resolved public PyPI addresses are allowed.")
    code = TEMPLATE.replace("ADDRESSES", repr(addresses))
    transport = {
        "actor": options.actor,
        "helper_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "sitecustomize_sha256": hashlib.sha256(code.encode()).hexdigest(),
        "resolved_at_utc": datetime.now(UTC).isoformat(),
        "positive_dns_cache": addresses,
        "lifetime_seconds_per_process": 900,
        "tls_verification": "unchanged; original HTTPS hostnames/certificates",
        "scope": "Temporary command-local DNS cache only; no package/advisory cache, "
        "dependency exclusion, TLS bypass, system/account configuration or pin change.",
        "source_before": verify_backend.source_manifest(),
    }
    with TemporaryDirectory(prefix="rentiva14-dns-") as directory:
        scratch = Path(directory)
        (scratch / "sitecustomize.py").write_text(code)
        environment = {
            **os.environ,
            "PIP_NO_CACHE_DIR": "1",
            "PIP_INDEX_URL": "https://pypi.org/simple",
            "PYTHONPATH": str(scratch) + os.pathsep + str(verify_backend.BACKEND),
        }
        try:
            if options.gate:
                # The gate owns/overrides PYTHONPATH with its private settings directory.
                # Put the same transparent DNS cache there without changing source/config.
                original = verify_backend.TemporaryDirectory

                @contextmanager
                def temporary(*args, **kwargs):
                    with original(*args, **kwargs) as name:
                        (Path(name) / "sitecustomize.py").write_text(code)
                        yield name

                with (
                    patch.dict(os.environ, environment),
                    patch.object(verify_backend, "TemporaryDirectory", temporary),
                    patch.object(
                        sys,
                        "argv",
                        ["verify_backend.py", "--phase", "gate", "--output", str(output)],
                    ),
                ):
                    review_gate.main()
            else:
                output.mkdir(parents=True, exist_ok=False)
                report = {
                    "actor": options.actor,
                    "commands": [],
                    "passed": False,
                    "source_before": transport["source_before"],
                }
                try:
                    verify_backend.execute(
                        "pip-audit",
                        [
                            str(verify_backend.BACKEND / ".venv/bin/pip-audit"),
                            "--strict",
                            "-r",
                            "requirements.txt",
                        ],
                        environment,
                        output,
                        [values.get(k, "") for k in ("SECRET_KEY", "DB_PASSWORD", "EMAIL_PASS")],
                        report,
                    )
                    report["passed"] = True
                finally:
                    report["source_after"] = verify_backend.source_manifest()
                    report["source_stable"] = report["source_before"] == report["source_after"]
                    report["passed"] = report["passed"] and report["source_stable"]
                    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
                if not report["passed"]:
                    raise SystemExit(1)
        finally:
            transport["source_after"] = verify_backend.source_manifest()
            transport["source_stable"] = transport["source_before"] == transport["source_after"]
            if output.is_dir():
                (output / "transport.json").write_text(json.dumps(transport, indent=2) + "\n")


if __name__ == "__main__":
    main()
