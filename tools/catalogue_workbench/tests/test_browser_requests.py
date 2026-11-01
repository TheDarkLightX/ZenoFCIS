"""In the page, requests never work against the person: a response that arrives late never replaces what they are
typing, and the catalogue recheck never holds back the readings of their request.

Each typing test drives the page in Chromium, holds one response until the person has typed, then releases it.
Typing in the notation makes every composition, reading and Precise English response still in flight stale;
sentences typed in the Precise English box are kept when a reading arrives, until the person applies them or loads a
goal. The tests run where Playwright and its Chromium are installed, as the browser check in web/browser_check.py
does."""
import importlib.util
import threading
import time
import unittest

from server import WorkbenchServer

PLAYWRIGHT = importlib.util.find_spec('playwright') is not None
TYPED_FACT = 'Fact "typed": "request" is "NeedsSearch".\n'
WAIT = 20  # seconds


@unittest.skipUnless(PLAYWRIGHT, 'Playwright is not installed')
class BrowserCase(unittest.TestCase):
    """A local server on an ephemeral port and one Chromium for the tests of a class."""
    @classmethod
    def setUpClass(cls):
        from playwright.sync_api import Error, sync_playwright
        cls.server = WorkbenchServer(('127.0.0.1', 0))
        cls.url = f'http://127.0.0.1:{cls.server.server_address[1]}/'
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch()
        except Error as error:  # Playwright without its browser: nothing here can be checked
            cls.tearDownClass(browser=False)
            raise unittest.SkipTest(f'Chromium for Playwright cannot start: {error}') from error

    @classmethod
    def tearDownClass(cls, browser=True):
        if browser:
            cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def open(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.goto(self.url)
        page.wait_for_selector('#example-select:not([disabled])')
        return page


class Startup(BrowserCase):
    def test_the_catalogue_is_rechecked_only_when_one_of_its_views_is_shown(self):
        asked = []

        def unavailable(route):  # answered here, so the test never waits for a recheck of several seconds
            asked.append(route.request.url)
            route.fulfill(status=503, content_type='application/json',
                          body='{"error": {"code": "unavailable", "message": "not served in this test"}}')
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.route('**/api/catalogue', unavailable)
        page.goto(self.url)
        page.wait_for_selector('#example-select:not([disabled])')
        page.select_option('#example-select', 'membership')
        with page.expect_response('**/api/zal-reading', timeout=WAIT * 1000):
            page.click('#load-example')
        self.assertEqual(asked, [])  # the request views were answered without any catalogue recheck
        with page.expect_response('**/api/catalogue', timeout=WAIT * 1000):
            page.click('#nav-evidence')
        # the status sits in the catalogue view, hidden while the evidence view is shown
        page.locator('#unified-status', has_text='could not').wait_for(state='attached', timeout=WAIT * 1000)
        with page.expect_response('**/api/catalogue', timeout=WAIT * 1000):
            page.click('#nav-catalogue')  # a failed load is tried again when a catalogue view is shown again
        self.assertEqual(len(asked), 2)


class LateResponses(BrowserCase):
    def setUp(self):
        self.page = self.open()
        self.page.select_option('#example-select', 'membership')
        with self.page.expect_response('**/api/zal-reading'):
            self.page.click('#load-example')
        self.page.wait_for_selector('#question-list input[value="first-index"]')

    def hold(self, pattern):
        """Hold the next request matching the pattern (later ones pass); returns a function that sends the held
        request and delivers its response."""
        held = []

        def handle(route):
            if held:
                route.continue_()
            else:
                held.append(route)
        self.page.route(pattern, handle)

        def release():
            deadline = time.monotonic() + WAIT
            while not held and time.monotonic() < deadline:
                self.page.wait_for_timeout(20)
            self.assertTrue(held, f'no request to {pattern} was made')
            held[0].fulfill(response=held[0].fetch())
        return release

    def type_into_notation(self, release):
        """Type a fact into the notation, then let the held response land; returns once the debounced reading of
        the typed text has been answered and handled."""
        self.page.click('#tab-notation')
        typed = self.page.input_value('#zal-source') + TYPED_FACT
        with self.page.expect_response('**/api/zal-reading', timeout=WAIT * 1000):
            self.page.fill('#zal-source', typed)
            release()
        self.page.wait_for_timeout(200)
        return typed

    def kept(self):
        """Wait until the page says the person's sentences were kept (it says so only after handling the response).
        Locators poll without evaluating code in the page, which its content security policy would refuse."""
        self.page.locator('#precise-status', has_text='kept').wait_for(timeout=WAIT * 1000)

    def test_a_late_composition_never_replaces_typed_notation(self):
        release = self.hold('**/api/zal-compose')
        self.page.click('#question-list input[value="first-index"]')  # an answer: the composition is held
        typed = self.type_into_notation(release)
        self.assertEqual(self.page.input_value('#zal-source'), typed)
        self.assertIn('Edited source', self.page.text_content('#source-state'))

    def test_a_late_precise_english_response_never_replaces_typed_notation(self):
        self.page.click('#tab-reading')
        self.page.click('#precise-details summary')
        release = self.hold('**/api/zal-precise')
        self.page.click('#apply-precise')
        typed = self.type_into_notation(release)
        self.assertEqual(self.page.input_value('#zal-source'), typed)

    def test_a_late_reading_never_replaces_sentences_being_written(self):
        release = self.hold('**/api/zal-reading')
        self.page.click('#tab-notation')
        self.page.fill('#zal-source', self.page.input_value('#zal-source') + TYPED_FACT)  # its reading is held
        self.page.click('#tab-reading')
        self.page.click('#precise-details summary')
        sentences = self.page.input_value('#precise-text') + 'A sentence the person is still writing'
        self.page.fill('#precise-text', sentences)
        release()
        self.kept()
        self.assertEqual(self.page.input_value('#precise-text'), sentences)

    def test_sentences_typed_while_others_are_applied_are_kept(self):
        self.page.click('#tab-reading')
        self.page.click('#precise-details summary')
        release = self.hold('**/api/zal-precise')
        self.page.click('#apply-precise')  # the sentences as they stand are sent, and the answer is held
        sentences = self.page.input_value('#precise-text') + 'A sentence written after pressing the button'
        self.page.fill('#precise-text', sentences)
        release()
        self.kept()
        self.assertEqual(self.page.input_value('#precise-text'), sentences)
        self.assertIn('Precise English', self.page.text_content('#source-state'))  # the sent sentences applied


if __name__ == '__main__':
    unittest.main()
