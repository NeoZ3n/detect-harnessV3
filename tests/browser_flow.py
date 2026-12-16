"""Optional real-browser exercise against the local service and PostgreSQL."""

import argparse
import os
import shutil
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


@contextmanager
def running(port):
    process = subprocess.Popen(
        [sys.executable, "-m", "core", "--port", str(port)],
        stdout=subprocess.PIPE,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
    )
    try:
        for line in process.stdout:
            if line.startswith("Single-use sign-in code: "):
                yield line.split(": ", 1)[1].strip()
                break
        else:
            raise RuntimeError("No launch code. Check database and server setup.")
    finally:
        # Stop only the worker launched by this test.
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


def verify(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}/"
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH") or shutil.which("chromium")
        )
        context = browser.new_context(
            viewport={"width": 1440, "height": 920}, reduced_motion="reduce"
        )
        external = []
        errors = []
        context.on(
            "request",
            lambda req: external.append(req.url) if not req.url.startswith(base) else None,
        )
        page = context.new_page()
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.set_default_timeout(8500)

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        def snap(name):
            page.evaluate("document.fonts.ready")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
            if directory:
                page.screenshot(path=directory / (name + ".png"), full_page=True)

        def login(code):
            page.get_by_label("Launch code", exact=True).fill(code)
            page.keyboard.press("Enter")
            page.get_by_role("heading", name="Print room handoff").wait_for()

        def state(cls):
            page.locator(".status." + cls).wait_for()

        def confirm(name):
            click(name)
            page.get_by_role("dialog").get_by_role("button", name=name, exact=True).click()

        with running(port) as token:
            page.goto(base)
            page.get_by_label("Launch code", exact=True).wait_for()
            snap("01-login")
            login(token)
            snap("02-setup")
            click("Original")
            expect(page.locator(".note")).to_contain_text("Mira Example")
            click("Masked")
            expect(page.locator(".note")).not_to_contain_text("Mira Example")
            page.get_by_role("button", name="Start run").focus()
            page.keyboard.press("Enter")
            state("awaiting_review")
            snap("03-review")
            stale = context.new_page()
            stale.goto(page.url)
            stale.locator(".status.awaiting_review").wait_for()
            click("Edit draft")
            click("Save revision")
            expect(page.locator(".revision")).to_have_text("Revision 2")
            stale.get_by_role("button", name="Approve", exact=True).click()
            expect(stale.get_by_role("alert")).to_contain_text("changed")
            stale.close()
            page.set_viewport_size({"width": 390, "height": 844})
            snap("04-mobile")
            page.set_viewport_size({"width": 1440, "height": 920})
            print("PASS  Masked view, keyboard start, two-tab conflict, mobile fit", flush=True)
        with running(port) as token:
            page.reload()
            login(token)
            state("awaiting_review")
            expect(page.locator(".revision")).to_have_text("Revision 2")
            expect(page.locator(".metrics")).to_contain_text("2 calls")
            click("Approve")
            state("completed")
            page.get_by_role("button", name="Run activity").click()
            expect(page.locator("#events")).to_contain_text("approved")
            snap("05-approved")
            print(
                "PASS  Process restart, reauthentication, revision 2 and two calls preserved, approval",
                flush=True,
            )
            # Retain only IDs made by this test. Never delete a pre-existing run.
            made = [page.url]
            for scenario, status in [
                ("budget", "budget_exhausted"),
                ("interrupt", "needs_reconciliation"),
                ("refusal", "refused"),
                ("invalid", "failed"),
                ("gate", "failed"),
                ("repair", "awaiting_review"),
                ("normal", "awaiting_review"),
            ]:
                click("New run")
                page.get_by_label("Scenario").select_option(scenario)
                click("Start run")
                state(status)
                assert page.url.startswith(base + "#run/") and page.url not in made
                made.append(page.url)
                if scenario == "interrupt":
                    snap("06-interrupted")
                    confirm("Resolve charge")
                    state("failed")
                    expect(page.locator(".metrics")).to_contain_text("1 call")
                if scenario == "repair":
                    expect(page.locator(".metrics")).to_contain_text("3 calls")
                    click("Reject")
                    state("rejected")
                if scenario == "normal":
                    confirm("Cancel run")
                    state("cancelled")
                print("PASS ", scenario, status, flush=True)
            for run_url in reversed(made):
                page.goto(run_url)
                confirm("Delete run")
                page.get_by_role("button", name="Start run").wait_for()
            click("Sign out")
            page.get_by_label("Launch code", exact=True).wait_for()
            assert not errors and not external, (errors, external)
            print("PASS  Deleted test runs, signed out, zero external browser requests", flush=True)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    verify(parser.parse_args().screenshots)
