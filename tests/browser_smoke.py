"""Run the Shift Tracker smoke tests using Playwright Chromium or WebKit."""
import datetime as dt
import os
import re
import socket
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from playwright.sync_api import expect, sync_playwright


BASE = os.getenv("SHIFT_TRACKER_URL")
offline = threading.Event()


class StaticFiles(SimpleHTTPRequestHandler):
    def do_GET(self):
        if offline.is_set():
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return
        super().do_GET()

    def log_message(self, *args):
        pass
NOW = dt.datetime(2026, 12, 9, 12, tzinfo=dt.timezone.utc)


def run():
    with sync_playwright() as playwright:
        engine = os.getenv("SHIFT_BROWSER", "chromium")
        binary = os.getenv("SHIFT_CHROMIUM") if engine == "chromium" else None
        browser = getattr(playwright, engine).launch(**({"executable_path": binary} if binary else {}))
        for width, mobile in [(320, True), (390, True), (1200, False)]:
            context = browser.new_context(viewport={"width": width, "height": 844}, is_mobile=mobile, has_touch=mobile, reduced_motion="reduce", color_scheme="dark" if mobile else "light")
            page = context.new_page()
            page.clock.set_fixed_time(NOW)
            page.add_init_script("""Object.defineProperty(navigator,'share',{
                value:async (data)=>{window.sharedShift=data;}});
                localStorage.setItem("padeswood.shift-tracker.theme","dark");
                localStorage.setItem("pw_theme","dark");
                localStorage.setItem("padeswood.shift-tracker.device.v1",
                  '{"notes":{"A":{"2026-11-9":"Previously stored note"}},"swaps":{}}');

            """)
            errors, external = [], []
            page.on("console", lambda msg: errors.append(msg.text) if "Content Security Policy" in msg.text else None)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: external.append(request.url) if not request.url.startswith(BASE) else None)
            page.goto(BASE, wait_until="networkidle")
            expect(page.locator("h1")).to_have_text("Padeswood Shift Tracker")
            expect(page.locator("footer .tracker-credit")).to_have_text("Created by Rob Jones")
            expect(page.locator("footer .tracker-credit")).to_be_visible()
            expect(page.locator(".tracker-shell, #splash, #bootShield, #licenceOverlay, input[type=password]")).to_have_count(0)
            expect(page.locator(".pill")).to_have_count(5)
            expect(page.locator("html")).to_have_css("color-scheme", "dark" if mobile else "light")
            expect(page.locator("#app-wrap")).to_have_css("background-color", "rgb(8, 11, 16)" if mobile else "rgb(251, 253, 255)")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab_bar = page.get_by_role("group", name="Tracker views")
            top = tab_bar.bounding_box()["y"]
            for view in ["Calendar", "Summary", "Search", "Today"]:
                chosen = tab_bar.get_by_role("button", name=view, exact=True)
                chosen.click()
                expect(chosen).to_have_attribute("aria-pressed","true")
                assert abs(tab_bar.bounding_box()["y"] - top) < 1, f"The tab bar moved on {view}: {top} to {tab_bar.bounding_box()} (scroll {page.evaluate("scrollY")})"
            tab_bar.get_by_role("button",name="Calendar",exact=True).focus()
            page.keyboard.press("Enter")
            expect(tab_bar.get_by_role("button",name="Calendar",exact=True)).to_be_focused()
            page.locator(".pill").filter(has_text="A").first.click()
            expect(page.get_by_text("Block 3 · Day 1 of 2").first).to_be_visible()
            page.get_by_role("button", name="Calendar", exact=True).click()
            expect(page.get_by_text("December 2026")).to_be_visible()
            page.locator("[title='Wed, 9 Dec 2026']").click()
            expect(page.get_by_role("button", name="Today", exact=True)).to_have_class("tab active")
            page.get_by_role("button", name="Summary", exact=True).click()
            expect(page.locator(".page")).to_contain_text("Dec")
            page.get_by_role("button", name="Search", exact=True).click()
            date_input = page.get_by_label("Search by Date", exact=True)
            expect(date_input).to_have_value("")
            christmas = page.locator("[data-holiday=christmas]")
            table = christmas.get_by_role("table", name="Christmas Day rota")
            expect(table).to_be_hidden()
            christmas.locator("summary").click()
            expect(table).to_be_visible()
            expect(christmas.locator(".holiday-range")).to_have_text("2026–2050")
            expect(table.locator("tbody tr")).to_have_count(25)
            expect(table.get_by_role("rowheader")).to_have_text([str(year) for year in range(2026, 2051)])
            assert table.locator(".holiday-crew").evaluate_all("""badges => {
                const colors = new Map([...document.querySelectorAll(".pill")].map(card => [
                    card.firstElementChild.textContent, getComputedStyle(card.firstElementChild).color
                ]));
                return colors.size === 5 && new Set(badges.map(badge => badge.textContent)).size === 5 &&
                    badges.every(badge => getComputedStyle(badge.querySelector(".holiday-crew-dot")).backgroundColor ===
                        colors.get(badge.textContent.trim().slice(-1)));
            }""")
            expect(table.get_by_role("columnheader", name="Day shift", exact=True)).to_be_visible()
            expect(table.get_by_role("columnheader", name="Night shift", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            xmas_2026 = table.get_by_role("row").filter(has=page.get_by_role("rowheader", name="2026", exact=True))
            expect(xmas_2026.get_by_role("rowheader")).to_have_attribute("aria-current", "true")
            visible_crews = xmas_2026.locator(".holiday-crew").all_text_contents()
            assert visible_crews == ["Shift A", "Shift E"], visible_crews
            expect(xmas_2026.locator(".holiday-turn")).to_have_text(["1st day", "1st night"])
            xmas_2027 = table.get_by_role("row").filter(has=page.get_by_role("rowheader", name="2027", exact=True))
            expect(xmas_2027.locator(".holiday-turn")).to_have_text(["2nd day", "2nd night"])
            assert table.locator(".holiday-turn").evaluate_all("""labels => labels.length === 50 &&
                labels.every(label => /^(1st|2nd) (day|night)$/.test(label.textContent))""")
            xmas_2026.get_by_role("cell").last.click()
            expect(date_input).to_have_value("2026-12-25")
            expect(page.locator("#search-date-results")).to_be_focused()
            expect(page.get_by_text("All shifts on 25 Dec 2026")).to_be_visible()
            xmas_2027.get_by_role("button", name="2027", exact=True).press("Enter")
            expect(date_input).to_have_value("2027-12-25")
            expect(page.get_by_text("All shifts on 25 Dec 2027")).to_be_visible()
            xmas_2026.get_by_role("button", name="2026", exact=True).click()
            expect(date_input).to_have_value("2026-12-25")
            page.get_by_role("button", name="Share this day").click()
            shared = page.evaluate("sharedShift.text")
            for team, duty in zip(visible_crews, ("Day", "Night")):
                assert any(team.split()[-1] + " Shift:" in line and duty.lower() in line.lower()
                           for line in shared.splitlines()), (team, duty, shared)
            date_input.fill("")
            christmas_filter = christmas.get_by_label("Filter by shift")
            expect(christmas_filter).to_have_value("")
            for team in "ABCDE":
                expected_years = table.get_by_role("row").filter(has_text="Shift " + team).get_by_role("rowheader").all_text_contents()
                assert 0 < len(expected_years) < 25
                christmas_filter.select_option(team)
                expect(table.get_by_role("rowheader")).to_have_text(expected_years)
                expect(table.locator(".holiday-crew")).to_have_text(["Shift " + team] * len(expected_years))
                expect(christmas.get_by_role("status")).to_have_text(f"Shift {team} works {len(expected_years)} of these 25 years.")
                christmas_filter.select_option("")
            new_year = page.locator("[data-holiday=new-year]")
            new_year.locator("summary").click()
            new_year_table = new_year.get_by_role("table", name="New Year’s Day rota")
            expect(new_year.locator(".holiday-range")).to_have_text("2027–2051")
            expect(new_year_table.get_by_role("rowheader")).to_have_text([str(y) for y in range(2027, 2052)])
            first_new_year = new_year_table.get_by_role("row").filter(has=page.get_by_role("rowheader", name="2027", exact=True))
            expect(first_new_year.locator(".holiday-crew")).to_have_text(["Shift E", "Shift D"])
            expect(first_new_year.locator(".holiday-turn")).to_have_text(["2nd day", "2nd night"])
            ny_filter = new_year.get_by_label("Filter by shift")
            ny_filter.select_option("D")
            expect(christmas_filter).to_have_value("")
            assert 0 < new_year_table.locator("tbody tr").count() < 25
            expect(first_new_year.locator(".holiday-crew")).to_have_text(["Shift D"])
            first_new_year.get_by_role("button", name="2027", exact=True).click()
            expect(date_input).to_have_value("2027-01-01")
            expect(page.get_by_text("All shifts on 1 Jan 2027")).to_be_visible()
            date_input.fill("")
            new_year.locator("summary").click()
            christmas.locator("summary").click()
            expect(table).to_be_hidden()
            input_box = date_input.bounding_box()
            panel_box = page.locator("#tracker-view").bounding_box()
            assert input_box["width"] <= min(256, panel_box["width"])
            assert input_box["x"] + input_box["width"] <= width
            date_input.evaluate("(node) => window.originalDateInput = node")
            date_input.focus()
            date_input.fill("2026-12-09")
            assert date_input.evaluate("(node) => node === window.originalDateInput")
            expect(date_input).to_be_focused()
            expect(page.get_by_text("All shifts on 9 Dec 2026")).to_be_visible()
            page.get_by_role("button", name="Share this day").click()
            visible_share = page.evaluate("sharedShift.text")
            assert "A Shift:" in visible_share
            page.locator("input[type=date]").fill("2027-02-17")
            page.get_by_role("button", name="Share this day").click()
            assert page.evaluate("sharedShift.text").splitlines()[2:] == visible_share.splitlines()[2:]
            page.locator("input[type=date]").fill("2026-12-09")
            date_input.fill("")
            expect(page.get_by_role("button", name="Share this day")).to_have_count(0)
            assert date_input.evaluate("(node) => node === window.originalDateInput")
            date_input.fill("2026-12-09")
            assert "Previously stored note" not in page.evaluate("sharedShift.text")
            expect(page.get_by_text("Previously stored note", exact=False)).to_have_count(0)
            page.emulate_media(color_scheme="light" if mobile else "dark")
            expect(page.locator("html")).to_have_css("color-scheme", "light" if mobile else "dark")
            expect(page.locator("#app-wrap")).to_have_css("background-color", "rgb(251, 253, 255)" if mobile else "rgb(8, 11, 16)")
            expect(page.get_by_text("All shifts on 9 Dec 2026")).to_be_visible()
            expect(page.get_by_text("Device data", exact=True)).to_have_count(0)
            expect(page.locator("input[type=file]")).to_have_count(0)
            page.reload()
            expect(page.locator("html")).to_have_css("color-scheme", "light" if mobile else "dark")
            page.wait_for_function("navigator.serviceWorker.controller !== null")
            offline.set()
            if os.getenv("SHIFT_TRACKER_URL"):
                context.set_offline(True)
            try:
                page.reload()
            finally:
                offline.clear()
            expect(page.get_by_text("Padeswood Shift Tracker", exact=True)).to_be_visible()
            expect(page.locator(".pill")).to_have_count(5)
            page.get_by_role("button", name="Search", exact=True).click()
            page.locator("[data-holiday=christmas] summary").click()
            expect(page.get_by_role("table", name="Christmas Day rota")).to_be_visible()
            page.emulate_media(color_scheme="dark" if mobile else "light")
            expect(page.locator("html")).to_have_css("color-scheme","dark" if mobile else "light")
            page.clock.set_fixed_time(NOW + dt.timedelta(days=1))
            page.evaluate("window.dispatchEvent(new Event('pageshow'))")
            page.get_by_role("button", name="Calendar", exact=True).click()
            expect(page.locator("[title='Thu, 10 Dec 2026']")).to_be_visible()
            page.locator("[title='Thu, 10 Dec 2026']").click()
            expect(page.get_by_role("button",name="Back to Today")).to_have_count(0)
            page.clock.set_fixed_time(dt.datetime(2026, 12, 26, 12, tzinfo=dt.timezone.utc))
            page.evaluate("window.dispatchEvent(new Event('pageshow'))")
            page.get_by_role("button", name="Search", exact=True).click()
            section = page.locator("[data-holiday=christmas]")
            if not section.evaluate("(section) => section.open"):
                section.locator("summary").click()
            expect(section.locator(".holiday-range")).to_have_text("2027–2051")
            expect(section.get_by_role("table").locator("tbody tr")).to_have_count(25)
            assert not errors, errors
            assert not external, external
            context.close()
        context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                                      has_touch=True, reduced_motion="reduce")
        page = context.new_page()
        page.clock.set_fixed_time(NOW)
        page.goto(BASE, wait_until="networkidle")
        body = page.locator("body")
        expect(body).to_have_attribute("data-motion-style", "original")
        expect(body).to_have_attribute("data-motion-always", "no")
        expect(page.locator(".hero-emoji").first).to_have_css("animation-name", "none")

        parts = urlsplit(page.url)
        preview = urlunsplit(parts._replace(query=urlencode(dict(parse_qs(parts.query), motion="enhanced"), doseq=True)))
        page.goto(preview, wait_until="networkidle")
        expect(body).to_have_attribute("data-motion-style", "enhanced")
        expect(body).to_have_attribute("data-motion-always", "yes")
        for team, expected in [("A", "motionSolarLift"), ("E", "motionMoonSail"),
                               ("B", "motionBedSway"), ("D", "motionPlaneArc")]:
            page.locator(".pill").filter(has_text=re.compile(r"^" + team)).first.click()
            expect(page.locator(".hero-emoji").first).to_have_css("animation-name", expected)
            expect(page.locator(".hero-emoji").first).to_have_css("animation-iteration-count", "infinite")
        expect(page.locator(".plane-smoke").first).to_have_css("animation-name", "motionContrail")
        settings = page.locator(".motion-settings")
        settings.locator("summary").click()
        settings.get_by_role("button", name="Keep this preview").click()
        assert "motion=" not in page.url
        page.reload(wait_until="networkidle")
        expect(body).to_have_attribute("data-motion-style", "enhanced")
        expect(body).to_have_attribute("data-motion-always", "yes")
        settings.locator("summary").click()
        settings.get_by_label("Animation style").select_option("original")
        expect(body).to_have_attribute("data-motion-style", "original")
        expect(body).to_have_attribute("data-motion-always", "yes")
        page.locator(".pill").filter(has_text=re.compile(r"^D")).first.click()
        expect(page.locator(".hero-emoji").first).to_have_css("animation-name", "heroPlaneGlide")
        settings.get_by_label("Always animate in Shift Tracker").uncheck()
        expect(body).to_have_attribute("data-motion-always", "no")
        expect(page.locator(".hero-emoji").first).to_have_css("animation-name", "none")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        context.close()
        browser.close()
    print(f"{engine} mobile and desktop: rota, motion preview and revert, sharing and offline passed.")


if __name__ == "__main__":
    if BASE:
        run()
    else:
        handler = partial(StaticFiles, directory=Path(__file__).resolve().parents[1])
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            BASE = f"http://127.0.0.1:{server.server_port}/"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                run()
            finally:
                server.shutdown()
                thread.join()
