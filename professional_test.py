import requests
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright

BASE_URL = "http://127.0.0.1:5055"
results = []
created_ids = []


def check(name, passed, detail=""):
    results.append((name, passed))
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    if detail:
        print("      ", detail)


def main():
    global created_ids

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        try:
            # 1. Dashboard and data persistence
            response = page.goto(BASE_URL, wait_until="networkidle")
            check("Dashboard loads", response.status == 200)

            before_response = page.request.get(f"{BASE_URL}/api/jobs")
            before_jobs = before_response.json()
            check("Existing applications API", before_response.status == 200)

            # 2. Create 5 uniquely named temporary applications
            for i in range(5):
                payload = {
                    "company": f"PRO_TEST_{uuid.uuid4().hex[:8]}",
                    "role": f"Test Role {i + 1}",
                    "location": "Hyderabad",
                    "work_mode": "Remote",
                    "job_type": "Internship",
                    "salary": "15000",
                    "application_date": "2026-12-04",
                    "status": "Applied"
                }

                response = page.request.post(
                    f"{BASE_URL}/api/jobs",
                    data=payload
                )

                if response.status in (200, 201):
                    data = response.json()
                    job_id = data.get("id") if isinstance(data, dict) else None
                    if job_id is None and isinstance(data, dict):
                        job = data.get("job", {})
                        job_id = job.get("id")
                    if job_id is not None:
                        created_ids.append(job_id)

            check("Create multiple test records", len(created_ids) == 5,
                  f"Created {len(created_ids)} of 5")

            # 3. Data persistence after refresh
            page.reload(wait_until="networkidle")
            after_jobs = page.request.get(f"{BASE_URL}/api/jobs").json()
            persisted = all(
                any(str(j.get("id")) == str(test_id) for j in after_jobs)
                for test_id in created_ids
            )
            check("Data persists after page refresh", persisted)

            # 4. Dashboard shows multiple records
            page.wait_for_timeout(500)
            visible_records = sum(
                1 for test_id in created_ids
                if page.locator("tr").filter(
                    has_text=next(
                        (j["company"] for j in after_jobs
                         if str(j.get("id")) == str(test_id)),
                        "NO_MATCH"
                    )
                ).count() > 0
            )
            check("Multiple records display in dashboard",
                  visible_records == len(created_ids),
                  f"Visible {visible_records} of {len(created_ids)}")

                       # 5. API repeated request test (20 requests)
            def health_request(_):
                try:
                    r = requests.get(
                        f"{BASE_URL}/api/health",
                        timeout=10
                    )
                    return r.status_code == 200
                except Exception as e:
                    print("Request error:", str(e))
                    return False

            with ThreadPoolExecutor(max_workers=5) as pool:
                outcomes = list(pool.map(health_request, range(20)))

            check(
                "20 repeated API requests",
                all(outcomes),
                f"{sum(outcomes)}/20 successful"
            )
            # 6. Broken internal links
            links = page.locator("a").evaluate_all(
                "(els) => els.map(a => ({text:a.innerText.trim(), href:a.getAttribute('href')}))"
            )
            broken_links = []
            for link in links:
                href = link["href"]
                if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                    continue
                if href.startswith("http"):
                    continue
                url = BASE_URL + href if href.startswith("/") else BASE_URL + "/" + href
                try:
                    r = page.request.get(url, timeout=10000)
                    if r.status >= 400:
                        broken_links.append((href, r.status))
                except Exception:
                    broken_links.append((href, "ERROR"))

            check("Internal links", len(broken_links) == 0,
                  str(broken_links) if broken_links else f"{len(links)} links inspected")

            # 7. Basic accessibility: buttons have accessible names
            unnamed_buttons = page.locator("button").evaluate_all(
                "(els) => els.filter(b => !(b.innerText.trim() || b.getAttribute('aria-label') || b.title)).length"
            )
            check("Buttons have accessible names", unnamed_buttons == 0,
                  f"Unnamed buttons: {unnamed_buttons}")

            # 8. CSV export
            csv = page.request.get(f"{BASE_URL}/api/export/csv")
            check("CSV export with multiple records",
                  csv.status == 200 and len(csv.body()) > 0)

            # 9. Browser JavaScript errors
            check("No browser JavaScript errors",
                  len(page_errors) == 0,
                  str(page_errors) if page_errors else "")

        except Exception as error:
            check("Professional test execution", False, str(error))

        finally:
            # Cleanup only the records created by this test
            cleanup_ok = True
            for job_id in created_ids:
                try:
                    r = page.request.delete(f"{BASE_URL}/api/jobs/{job_id}")
                    if r.status not in (200, 204):
                        cleanup_ok = False
                except Exception:
                    cleanup_ok = False

            if created_ids:
                check("Temporary test data cleanup", cleanup_ok)

            browser.close()

    print("\n" + "=" * 45)
    print("       PROFESSIONAL TEST REPORT")
    print("=" * 45)
    passed = sum(1 for _, status in results if status)
    failed = len(results) - passed
    print("PASSED :", passed)
    print("FAILED :", failed)
    print("TOTAL  :", len(results))
    print("=" * 45)
    print("ALL TESTS PASSED!" if failed == 0 else "CHECK FAILED TESTS ABOVE.")


if __name__ == "__main__":
    main()
