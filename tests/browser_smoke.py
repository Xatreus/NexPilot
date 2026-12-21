"""Exercise the real workspace with an isolated local server and Chromium."""

import os
import socket
import sys
import tempfile
import time
from contextlib import chdir, contextmanager
from pathlib import Path
from threading import Thread

import uvicorn
from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright


@contextmanager
def workspace():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    with tempfile.TemporaryDirectory() as tmp, chdir(tmp), socket.socket() as sock:
        os.environ.update(
            ENVIRONMENT="development",
            ADMIN_DEFAULT_PROVIDER="",
            DATABASE_URL="sqlite:///./history.db",
            ENCRYPTION_KEY=Fernet.generate_key().decode(),
            GITHUB_TOKEN="",
            OPENROUTER_API_KEY="",
            WORKSPACE_PASSWORD="",
        )
        project = Path(tmp) / "example"
        project.mkdir()
        (project / "main.py").write_text("def invoice_total(items):\n    return sum(items)\n")
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config("app.main:app", log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started, "Test workspace did not start"
            yield f"http://127.0.0.1:{sock.getsockname()[1]}/", project
        finally:
            server.should_exit = True
            thread.join(timeout=5)


def check_workspace(page, origin, project):
    # Simulate an embedded browser changing the location without firing hashchange.
    page.add_init_script(
        "window.addEventListener('hashchange', e => e.stopImmediatePropagation(), true)"
    )
    page.goto(origin + "#overview")
    expect(page.locator("#wave")).to_be_visible()
    expect(page.locator("#nex-launcher .bot")).to_be_visible()
    expect(page.locator(".bot")).to_have_count(1)

    menu = page.locator("header [data-action=menu]")

    def navigate(route, title, content, mobile=False):
        if mobile:
            menu.click()
        link = page.locator(f'nav a[href="#{route}"]')
        link.click()
        expect(page).to_have_url(origin + "#" + route)
        expect(link).to_have_attribute("aria-current", "page")
        expect(page.locator("main h1")).to_have_text(title)
        expect(page.locator(content).first).to_be_visible()
        if mobile:
            expect(menu).to_have_attribute("aria-expanded", "false")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    navigate("jobs", "Tasks", "#job-list .blank")
    navigate("activity", "Activity", "#events .blank")
    navigate("plan", "Planner", "#plan textarea[name=task]")
    page.fill("[name=task]", "Add regression tests for invoice totals")
    page.press("[name=task]", "Control+Enter")
    first_step = page.locator("[data-step]").first
    first_step.check()
    page.reload()
    expect(first_step).to_be_checked()
    navigate("activity", "Activity", "#events .event")
    page.go_back()
    expect(first_step).to_be_checked()
    page.go_forward()
    expect(page.locator("#events .event").first).to_be_visible()

    navigate("ask", "Ask codebase", "#ask textarea")
    question = "Where is invoice_total defined?"
    page.fill("#ask textarea", question)
    page.press("#ask textarea", "Enter")
    expect(page.locator("#connect")).to_be_visible()
    page.locator("#folder-upload").set_input_files(str(project))
    page.route("**/repositories/folder", lambda route: route.abort("connectionreset"), times=1)
    page.click("#open-folder")
    expect(page.locator("#modal")).to_be_hidden()
    expect(page.locator("#ask textarea")).to_have_value(question)
    page.press("#ask textarea", "Enter")
    expect(page.locator(".source").first).to_contain_text("main.py")

    page.fill("#ask textarea", "Where is it?")
    with page.expect_response("**/api/v1/ask") as follow:
        page.press("#ask textarea", "Enter")
    assert follow.value.request.post_data_json["conversation_id"]
    expect(page.locator(".source").first).to_contain_text("main.py")
    page.get_by_role("button", name="New chat", exact=True).click()
    expect(page.locator("#ask textarea")).to_have_value("")
    page.fill("#ask textarea", question)
    page.press("#ask textarea", "Enter")
    expect(page.locator(".source").first).to_be_visible()

    # Retain the working folder and the GitHub input on persistent failure.
    page.click("#switch")
    repo = page.locator("#connect input[name=url]")
    repo.fill("github.com/example/test")
    attempts = []

    def offline(route):
        attempts.append(route.request.post_data_json)
        route.abort("connectionreset")

    page.route("**/repositories/inspect", offline)
    page.click("#connect button.primary")
    expect(page.locator("#connect .error")).to_contain_text("retry")
    assert len(attempts) == 2 and attempts[0] == attempts[1]
    assert attempts[0]["repository_url"] == "https://github.com/example/test"
    expect(repo).to_have_value("github.com/example/test")
    expect(repo).to_be_enabled()
    page.keyboard.press("Escape")
    expect(page.locator(".source").first).to_contain_text("main.py")
    page.set_viewport_size({"width": 390, "height": 844})
    page.emulate_media(reduced_motion="reduce")
    navigate("jobs", "Tasks", "#job-list .blank", mobile=True)
    navigate("jobs", "Tasks", "#job-list .blank", mobile=True)
    navigate("plan", "Planner", "#plan textarea[name=task]", mobile=True)
    navigate("activity", "Activity", "#events .event", mobile=True)
    navigate("ask", "Ask codebase", ".source", mobile=True)
    menu.click()
    page.keyboard.press("Escape")
    expect(menu).to_be_focused()
    page.click("#nex-launcher")
    page.click("#nex-prompts button:first-child")
    expect(page.locator(".nex-jump")).to_be_visible()
    page.click("#nex-close")
    expect(page.locator("#nex-launcher")).to_be_focused()


if __name__ == "__main__":
    with workspace() as (origin, project), sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        check_workspace(page, origin, project)
        assert not errors, errors
        browser.close()
    print("Desktop and mobile workspace checks passed.")
