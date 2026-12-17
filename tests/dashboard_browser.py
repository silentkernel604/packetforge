"""Run the built dashboard against an isolated directory, no lab hardware required."""
import json
import shutil
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    with tempfile.TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp)
        for cmd in [["iperf3","-s","-B","127.0.0.1"],
                    ["dashboard/packetforge-dashboard","-results",temp,"-port","8793","--",
                     "linux","--interfaces","lo","--no-bpf","--iperf","127.0.0.1",
                     "--seconds","4","--repeat","1","--profiles","tcp-single"]]:
            proc = stack.enter_context(subprocess.Popen(cmd,stdout=subprocess.DEVNULL))
            stack.callback(proc.terminate)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=None if __import__("os").getenv("CI") else shutil.which("chromium"))
            page = browser.new_page()
            errors = []
            page.on("pageerror",lambda err: errors.append(str(err)))
            page.set_default_timeout(15000)
            url = "http://127.0.0.1:8793"
            assert proc.poll() is None
            page.goto(url)
            text = page.get_by_text
            text("Demo",exact=True).click()
            assert text("Export report").is_disabled()
            text("Exit demo").click()
            text("Start test").click()
            text("Live hardware",exact=False).wait_for()
            text("View loopback",exact=False).wait_for()
            assert text("Export report").is_disabled()
            text("View loopback",exact=False).click()
            assert text("Compare results").is_disabled()
            text("Hardware",exact=True).click()
            page.locator(".history tbody tr").first.wait_for()
            with page.expect_download() as dl:
                text("Export report").click()
            assert "smoke" in dl.value.path().read_text()
            text("Back to forwarding").click()
            trial = json.loads(Path("tests/fixtures/trials/valid/linux-single.json").read_text())
            trial["cpu_pct"] = {f"cpu{i}":i for i in range(64)}
            (root/"test.json").write_text(json.dumps(trial))
            (root/"bad.json").write_text("{")
            text("CPU 63",exact=True).wait_for(state="attached")
            text("Compare results").click()
            page.get_by_label("Close").click()
            text("Start test").click()
            text("Benchmark running",exact=False).wait_for()
            time.sleep(.45)
            text("Stop",exact=True).click()
            text("Stopped",exact=True).wait_for()
            assert "cancelled" in [json.loads(p.read_text())["state"] for p in root.glob("*/manifest.json")]
            (root/"test.json").write_bytes(Path("tests/fixtures/trials/valid/cloud-direct.json").read_bytes())
            text("guest-visible client baseline",exact=False).wait_for()
            assert text("Compare results").is_disabled()
            with page.expect_download() as dl:
                text("Export report").click()
            csv = dl.value.path().read_text()
            assert all(x in csv for x in ("cloud-vm","direct","configured_ceiling_mbps","baseline"))
            assert not errors, errors
            browser.close()
            print("PASS browser, cancellation, smoke isolation, CSV, history and 64 cores")


if __name__=="__main__":
    main()
