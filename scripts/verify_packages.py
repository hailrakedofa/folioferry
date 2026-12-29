"""Exercise the installed and portable distribution outside the source checkout, offline."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

def verify(release):
    app = release / "FolioFerry-0.1.2.pyz"
    wheel = release / "folioferry-0.1.2-py3-none-any.whl"
    with TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        site = base / "site"
        subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps", "--target", str(site), str(wheel)], check=True, cwd=base)
        for kind, cmd, py_path in [("portable", [sys.executable, "-I", str(app)], ""), ("wheel", [sys.executable, "-m", "folioferry"], str(site))]:
            env = {**os.environ, "PYTHONPATH": py_path, "PYTHONDONTWRITEBYTECODE": "1"}
            intake = base / kind
            intake.mkdir()
            (intake / "test.pdf").write_bytes(b"Fictional test document.")
            cmd += ["--state", str(base / ("state-" + kind))]
            def run(*args):
                return json.loads(subprocess.check_output(cmd + list(args), cwd=base, env=env))
            plan = run("plan", str(intake))
            batch = run("apply", str(intake), "--confirm", plan["id"], "--file", "test.pdf")
            assert batch["items"][0]["status"] == "moved"
            assert (intake / "Documents" / "test.pdf").read_bytes() == b"Fictional test document."
            assert run("undo", str(intake), batch["id"])["items"][0]["status"] == "undone"
            proc = subprocess.Popen(cmd + ["desk", str(intake), "--no-browser"], cwd=base, env=env, stdout=subprocess.PIPE, text=True)
            try:
                assert "FolioFerry" in proc.stdout.readline()
                address = proc.stdout.readline().strip().split(" ", 1)[1]
                origin, token = address.split("/#")
                assert b"FolioFerry" in urlopen(origin).read()
                for resource in ["/desk.css", "/desk.js"]:
                    assert len(urlopen(origin + resource).read()) > 3000
                response = json.load(urlopen(Request(origin + "/api/desk", headers={"X-Folio-Session": token})))
                assert response["history"][0]["undone"] == 1
            finally:
                proc.terminate()
                proc.wait()
            print(kind, "standalone CLI round-trip, assets and actual loopback state: PASS")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("release", type=Path)
    verify(parser.parse_args().release.resolve())
