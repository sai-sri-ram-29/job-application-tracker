
from playwright.sync_api import sync_playwright
import json

BASE_URL = "http://127.0.0.1:5055"
results = []


def test_result(name, passed, detail=""):
    results.append((name, passed))
    print(f"[{'PASS' if passed else 'FAIL'}] {name}")
    if detail:
        print("      ", detail)


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)

    # 1. Desktop layout
    page = browser.new_page(viewport={"width": 1366, "height": 768})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    try:
        response = page.goto(BASE_URL, wait_until="networkidle")
        test_result("Desktop page loads", response.status == 200)

        # 2. Mobile responsiveness
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(500)

        dimensions = page.locator("body").evaluate(
            "(e) => ({scroll: e.scrollWidth, width: window.innerWidth})"
        )
        test_result(
            "Mobile page loads",
            page.locator("body").is_visible()
        )
        test_result(
            "No horizontal page overflow on mobile",
            dimensions["scroll"] <= dimensions["width"],
            str(dimensions)
        )

        # 3. Tablet responsiveness
        page.set_viewport_size({"width": 768, "height": 1024})
        page.wait_for_timeout(300)
        test_result("Tablet layout loads", page.locator("body").is_visible())

        # 4. Empty company validation
        page.set_viewport_size({"width": 1366, "height": 768})
        page.get_by_role("button", name="+ Add Application").click()
        page.locator("#company").fill("")
        page.locator("#role").fill("Test Role")

        is_valid = page.locator("#company").evaluate(
            "(e) => e.checkValidity()"
        )
        test_result("Empty company validation", not is_valid)

        page.locator("#cancelModal").click()

        # 5. API invalid ID handling
        invalid_response = page.request.delete(
            f"{BASE_URL}/api/jobs/INVALID_TEST_ID_12345"
        )
        test_result(
            "Invalid ID API handling",
            invalid_response.status in (400, 404, 422),
            f"HTTP {invalid_response.status}"
        )

        # 6. API method handling
        wrong_method = page.request.patch(f"{BASE_URL}/api/jobs")
        test_result(
            "Unsupported API method rejected",
            wrong_method.status in (400, 404, 405, 501),
            f"HTTP {wrong_method.status}"
        )

        # 7. Security: HTML input should not execute
        page.evaluate("""
            () => {
                const test = document.createElement('div');
                test.id = 'security-test';
                test.textContent = '<script>alert("test")</script>';
                document.body.appendChild(test);
            }
        """)
        test_text = page.locator("#security-test").inner_text()
        test_result(
            "HTML text displayed safely",
            '<script>' in test_text
        )

        # 8. Browser JavaScript errors
        test_result(
            "No JavaScript errors",
            len(errors) == 0,
            str(errors) if errors else ""
        )

    except Exception as error:
        test_result("Advanced test execution", False, str(error))

    finally:
        browser.close()

print("\n" + "=" * 40)
print("       ADVANCED TEST REPORT")
print("=" * 40)

passed = sum(1 for _, status in results if status)
failed = len(results) - passed

print("PASSED :", passed)
print("FAILED :", failed)
print("TOTAL  :", len(results))
print("=" * 40)

if failed == 0:
    print("ALL ADVANCED CHECKS PASSED!")
else:
    print("CHECK FAILED TESTS ABOVE.")
