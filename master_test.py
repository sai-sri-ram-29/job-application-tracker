
import time
import json
import uuid
import requests
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:5055"
BROWSERS = ["chromium", "firefox", "webkit"]

results = []
created_ids = []
start_time = time.time()


def check(category, name, passed, detail=""):
    status = "PASS" if passed else "FAIL"
    results.append({
        "category": category,
        "test": name,
        "status": status,
        "detail": str(detail)
    })
    print(f"[{status}] {category}: {name}")
    if detail:
        print("       ", detail)


def skip(category, name, reason):
    results.append({
        "category": category,
        "test": name,
        "status": "SKIP",
        "detail": str(reason)
    })
    print(f"[SKIP] {category}: {name}")
    print("       ", reason)


def get_test_id(data):
    if not isinstance(data, dict):
        return None
    if data.get("id") is not None:
        return data["id"]
    if isinstance(data.get("job"), dict):
        return data["job"].get("id")
    return None


def create_test_jobs():
    global created_ids

    for i in range(5):
        payload = {
            "company": f"MASTER_TEST_{uuid.uuid4().hex[:8]}",
            "role": f"Test Role {i + 1}",
            "location": "Hyderabad",
            "work_mode": "Remote",
            "job_type": "Internship",
            "salary": "15000",
            "application_date": "2026-12-04",
            "status": "Applied"
        }

        try:
            response = requests.post(
                f"{BASE_URL}/api/jobs",
                json=payload,
                timeout=10
            )

            if response.status_code in (200, 201):
                job_id = get_test_id(response.json())
                if job_id is not None:
                    created_ids.append(job_id)

        except Exception as error:
            print("Create error:", error)

    return len(created_ids)


def run_browser_tests(playwright, browser_name):
    browser_type = getattr(playwright, browser_name)

    try:
        browser = browser_type.launch(headless=True)
    except Exception as error:
        skip("Cross-browser", browser_name, f"Browser unavailable: {error}")
        return

    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    try:
        response = page.goto(BASE_URL, wait_until="networkidle", timeout=30000)

        check(
            "Cross-browser",
            f"{browser_name} dashboard loads",
            response is not None and response.status == 200
        )

        check(
            "Cross-browser",
            f"{browser_name} page title",
            "JobTrack" in page.title()
        )

        # Mobile viewport
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)

        dimensions = page.locator("body").evaluate(
            "(e) => ({scroll:e.scrollWidth,width:window.innerWidth})"
        )

        check(
            "Compatibility",
            f"{browser_name} mobile layout",
            dimensions["scroll"] <= dimensions["width"],
            dimensions
        )

        # Basic keyboard access
        page.set_viewport_size({"width": 1366, "height": 768})
        page.keyboard.press("Tab")

        check(
            "Accessibility",
            f"{browser_name} keyboard navigation",
            page.evaluate("document.activeElement !== document.body")
        )

        # Buttons should have accessible names
        unnamed = page.locator("button").evaluate_all(
            "(els) => els.filter(b => !(b.innerText.trim() || b.getAttribute('aria-label') || b.title)).length"
        )

        check(
            "Accessibility",
            f"{browser_name} named buttons",
            unnamed == 0,
            f"Unnamed buttons: {unnamed}"
        )

        # Basic search input check
        search = page.locator("#searchInput")
        check(
            "Accessibility",
            f"{browser_name} search field available",
            search.count() == 1
        )

        # Basic XSS safety check: type harmless test payload, do not submit
        dialogs = []
        page.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))

        search.fill('<script>alert("MASTER_TEST")</script>')
        page.wait_for_timeout(300)

        injected_scripts = page.locator(
            'script:has-text("MASTER_TEST")'
        ).count()

        check(
            "Security",
            f"{browser_name} search input does not execute script",
            len(dialogs) == 0 and injected_scripts == 0
        )

        check(
            "Browser stability",
            f"{browser_name} no JavaScript errors",
            len(errors) == 0,
            errors if errors else ""
        )

    except Exception as error:
        check(
            "Cross-browser",
            f"{browser_name} test execution",
            False,
            error
        )

    finally:
        browser.close()


def main():
    print("\n===== MASTER TEST SUITE STARTED =====\n")

    # 1. Backend health
    try:
        response = requests.get(f"{BASE_URL}/api/health", timeout=10)
        check("Backend", "Health endpoint", response.status_code == 200)
    except Exception as error:
        check("Backend", "Server reachable", False, error)
        print("\nServer is not reachable. Start Flask and run again.")
        return

    # 2. Create temporary records
    count = create_test_jobs()
    check("Data", "Create temporary records", count == 5, f"{count}/5 created")

    try:
        # 3. Data persistence
        jobs_response = requests.get(f"{BASE_URL}/api/jobs", timeout=10)
        jobs = jobs_response.json()

        persisted = all(
            any(str(job.get("id")) == str(test_id) for job in jobs)
            for test_id in created_ids
        )

        check("Data", "Temporary records persist in API", persisted)

        # 4. Performance: repeated requests
        def health_request(_):
            try:
                r = requests.get(f"{BASE_URL}/api/health", timeout=10)
                return r.status_code == 200
            except Exception:
                return False

        request_start = time.time()

        with ThreadPoolExecutor(max_workers=5) as pool:
            outcomes = list(pool.map(health_request, range(20)))

        request_time = round(time.time() - request_start, 2)

        check(
            "Performance",
            "20 concurrent health requests",
            all(outcomes),
            f"{sum(outcomes)}/20 successful in {request_time}s"
        )

        # 5. API response timing
        timing_start = time.time()
        api_response = requests.get(f"{BASE_URL}/api/jobs", timeout=15)
        api_time = round((time.time() - timing_start) * 1000, 2)

        check(
            "Performance",
            "Jobs API response under 3 seconds",
            api_response.status_code == 200 and api_time < 3000,
            f"{api_time} ms"
        )

        # 6. CSV export
        csv_response = requests.get(
            f"{BASE_URL}/api/export/csv",
            timeout=15
        )

        check(
            "Final QA",
            "CSV export",
            csv_response.status_code == 200 and len(csv_response.content) > 0
        )

        # 7. Invalid ID handling
        invalid = requests.delete(
            f"{BASE_URL}/api/jobs/MASTER_INVALID_ID",
            timeout=10
        )

        check(
            "Security",
            "Invalid record ID rejected",
            invalid.status_code in (400, 404, 422),
            f"HTTP {invalid.status_code}"
        )

        # 8. Unsupported method
        wrong_method = requests.patch(
            f"{BASE_URL}/api/jobs",
            timeout=10
        )

        check(
            "Security",
            "Unsupported API method rejected",
            wrong_method.status_code in (400, 404, 405, 501),
            f"HTTP {wrong_method.status_code}"
        )

        # 9. Cross-browser checks
        with sync_playwright() as playwright:
            for browser_name in BROWSERS:
                run_browser_tests(playwright, browser_name)

    except Exception as error:
        check("Master Suite", "Execution", False, error)

    finally:
        # 10. Cleanup only IDs created by this test
        cleanup_ok = True

        for test_id in created_ids:
            try:
                response = requests.delete(
                    f"{BASE_URL}/api/jobs/{test_id}",
                    timeout=10
                )
                if response.status_code not in (200, 204):
                    cleanup_ok = False
            except Exception:
                cleanup_ok = False

        check(
            "Final QA",
            "Temporary test data cleanup",
            cleanup_ok
        )

    # 11. Final report
    passed = sum(1 for item in results if item["status"] == "PASS")
    failed = sum(1 for item in results if item["status"] == "FAIL")
    skipped = sum(1 for item in results if item["status"] == "SKIP")
    duration = round(time.time() - start_time, 2)

    report = {
        "project": "Job Application Tracker",
        "date": datetime.now().isoformat(timespec="seconds"),
        "duration_seconds": duration,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "total": len(results),
        "results": results
    }

    with open("master_test_report.json", "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4)

    print("\n" + "=" * 45)
    print("          MASTER TEST REPORT")
    print("=" * 45)
    print("PASSED :", passed)
    print("FAILED :", failed)
    print("SKIPPED:", skipped)
    print("TOTAL  :", len(results))
    print("TIME   :", duration, "seconds")
    print("=" * 45)

    if failed == 0 and skipped == 0:
        print("ALL MASTER TESTS PASSED!")
    elif failed == 0:
        print("NO FAILURES, BUT SOME TESTS WERE SKIPPED.")
    else:
        print("SOME TESTS FAILED. CHECK THE REPORT.")

    print("\nReport saved: master_test_report.json")


if __name__ == "__main__":
    main()
