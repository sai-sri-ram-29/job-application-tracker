from playwright.sync_api import sync_playwright
from datetime import date
import time

BASE_URL = "http://127.0.0.1:5055"
COMPANY = "AUTO_TEST_" + str(int(time.time()))
ROLE = "Playwright Test Developer"

passed = 0
failed = 0
browser = None
page = None


def check(name, condition, detail=""):
    global passed, failed

    if condition:
        passed += 1
        print(f"[PASS] {name}")
    else:
        failed += 1
        print(f"[FAIL] {name} {detail}")


def get_jobs():
    response = page.request.get(f"{BASE_URL}/api/jobs")
    if response.status != 200:
        return []

    data = response.json()

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        return data.get("jobs", [])

    return []


def cleanup_test_job():
    try:
        for job in get_jobs():
            if job.get("company") == COMPANY:
                job_id = job.get("id") or job.get("job_id")

                if job_id:
                    page.request.delete(
                        f"{BASE_URL}/api/jobs/{job_id}"
                    )
                    print("[CLEANUP] Temporary test job removed")
    except Exception as error:
        print("[CLEANUP WARNING]", error)


with sync_playwright() as p:
    try:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        js_errors = []
        page.on("pageerror", lambda error: js_errors.append(str(error)))

        # 1. SERVER HEALTH
        health = page.request.get(f"{BASE_URL}/api/health")
        check("Server health", health.status == 200)

        # 2. DASHBOARD LOAD
        page.goto(BASE_URL)
        page.wait_for_load_state("networkidle")

        check(
            "Dashboard loads",
            "JobTrack" in page.title()
        )

        # 3. ADD APPLICATION
        page.get_by_role(
            "button", name="+ Add Application"
        ).click()

        page.locator("#company").fill(COMPANY)
        page.locator("#role").fill(ROLE)
        page.locator("#location").fill("Hyderabad")
        page.locator("#work_mode").select_option(label="Remote")
        page.locator("#job_type").fill("Internship")
        page.locator("#salary").fill("15000")
        page.locator("#application_date").fill(date.today().isoformat())
        page.locator("#status").select_option(label="Applied")

        page.locator("#saveJobButton").click()

        page.get_by_text(COMPANY, exact=True).wait_for(timeout=10000)

        check(
            "Add application",
            page.get_by_text(COMPANY, exact=True).count() > 0
        )

        # 4. SEARCH
        search = page.locator("#searchInput")
        search.fill(COMPANY)

        page.wait_for_timeout(700)

        check(
            "Search application",
            page.get_by_text(COMPANY, exact=True).count() > 0
        )

        search.fill("")
        page.wait_for_timeout(500)

        # 5. STATUS FILTER
        page.locator("#statusFilter").select_option(label="Applied")
        page.wait_for_timeout(500)

        check(
            "Status filter",
            page.get_by_text(COMPANY, exact=True).count() > 0
        )

        # 6. WORK MODE FILTER
        page.locator("#workModeFilter").select_option(label="Remote")
        page.wait_for_timeout(500)

        check(
            "Work mode filter",
            page.get_by_text(COMPANY, exact=True).count() > 0
        )

        # Reset filters
        page.locator("#statusFilter").select_option(label="All Statuses")
        page.locator("#workModeFilter").select_option(label="All Work Modes")
        page.wait_for_timeout(500)

        # 7. EDIT APPLICATION
        row = page.locator("tbody tr").filter(has_text=COMPANY)
        buttons = row.locator("button")

        button_count = buttons.count()
        print("ROW ACTION BUTTONS:", button_count)

        if button_count >= 1:
            # Usually first action button is Edit
            buttons.nth(0).click()
            page.wait_for_timeout(300)

            if page.locator("#jobForm").is_visible():
                page.locator("#role").fill("Updated Playwright Developer")
                page.locator("#saveJobButton").click()
                page.wait_for_timeout(1000)

                check(
                    "Edit application",
                    page.get_by_text(
                        "Updated Playwright Developer",
                        exact=True
                    ).count() > 0
                )
            else:
                check("Edit application", False, "Edit form did not open")
        else:
            check("Edit application", False, "No action buttons found")

        # 8. STATS API
        stats = page.request.get(f"{BASE_URL}/api/stats")
        check("Statistics API", stats.status == 200)

        # 9. CSV EXPORT
        csv_response = page.request.get(f"{BASE_URL}/api/export/csv")

        check(
            "CSV export",
            csv_response.status == 200
            and len(csv_response.body()) > 0
        )

        # 10. DELETE APPLICATION
        row = page.locator("tbody tr").filter(has_text=COMPANY)
        buttons = row.locator("button")

        if buttons.count() >= 2:
            page.on("dialog", lambda dialog: dialog.accept())
            buttons.last.click()

            try:
                page.get_by_text(COMPANY, exact=True).wait_for(
                    state="detached",
                    timeout=7000
                )
                check("Delete application", True)
            except Exception:
                check("Delete application", False, "Record still visible")
        else:
            check("Delete application", False, "Delete button not found")

        # 11. JAVASCRIPT ERRORS
        check(
            "No JavaScript errors",
            len(js_errors) == 0,
            str(js_errors)
        )

    except Exception as error:
        print("\n[TEST ERROR]", str(error))

    finally:
        if page:
            cleanup_test_job()

        if browser:
            browser.close()

print("\n================================")
print("       AUTOMATED TEST REPORT")
print("================================")
print("PASSED :", passed)
print("FAILED :", failed)
print("TOTAL  :", passed + failed)
print("================================")