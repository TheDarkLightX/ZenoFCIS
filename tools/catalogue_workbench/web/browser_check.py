"""Real-browser check of the local workbench page: flows, console errors, keyboard reach and narrow layout.

From the repository root:
    python3 -B tools/catalogue_workbench/web/browser_check.py --out REPORT.json [--screenshots DIR]

Starts the loopback server in this process, drives headless Chromium through Playwright, and writes a JSON report
to a new file. Exit 0: every check passed. Exit 1: a check failed. Exit 2: NOT RUN, because Playwright or its
browser is unavailable (never a pass). This is one browser engine at two viewport sizes on one host; it is not
cross-browser, screen-reader or visual-regression qualification.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import threading

WORKBENCH = Path(__file__).resolve().parents[1]
if str(WORKBENCH) not in sys.path:
    sys.path.insert(0, str(WORKBENCH))

WORKBENCH_CONTROLS = ('nav-catalogue', 'example-select', 'load-example', 'tab-questions', 'start-search', 'export-evidence')
CATALOGUE_CONTROLS = ('nav-workbench', 'unified-kind', 'unified-grade', 'unified-filter', 'unified-classes', 'unified-query',
                      'unified-clear')


def keyboard_reach(page, controls):
    """Tab from the top of the current view; return the controls that focus never reached."""
    page.evaluate("document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0)")
    reached = set()
    for _ in range(300):
        page.keyboard.press('Tab')
        focused = page.evaluate("document.activeElement ? document.activeElement.id : ''")
        if focused:
            reached.add(focused)
        if all(name in reached for name in controls):
            break
    return [name for name in controls if name not in reached]


def run(out, screenshots=None):
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError:
        return 2, {'status': 'not-run', 'reason': 'Playwright is not installed'}
    from server import WorkbenchServer
    server = WorkbenchServer(('127.0.0.1', 0))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_address[1]}/'
    checks, problems = {}, []

    def check(name, ok, detail=None):
        checks[name] = {'ok': bool(ok), 'detail': detail}
        if not ok:
            problems.append(name)

    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch()
            except Exception as error:  # the browser binary is missing or cannot start here
                return 2, {'status': 'not-run', 'reason': f'Chromium did not start: {type(error).__name__}'}
            try:
                page = browser.new_page(viewport={'width': 1366, 'height': 900})
                errors = []
                page.on('console', lambda message: errors.append(message.text) if message.type == 'error' else None)
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(url)
                expect(page.locator('#connection-status')).to_contain_text('connected', timeout=30000)
                check('bootstrap-connected', True)
                expect(page.locator('#start-search')).to_be_enabled(timeout=30000)
                options = page.locator('#example-select option').count()
                check('four-goal-examples', options == 4, options)
                page.select_option('#example-select', 'first-original-index')
                page.click('#load-example')
                page.fill('#candidate-budget', '7')
                page.click('#start-search')
                expect(page.locator('#run-status')).to_have_text(re.compile('equivalent|refuted|unknown|failed|cancelled|completed', re.I),
                                                                  timeout=60000)
                status = page.text_content('#run-status')
                check('search-completes', status is not None, status)
                check('export-enabled-after-completion', page.is_enabled('#export-evidence'), status)
                check('plans-render-as-steps', page.locator('#candidate-results .plan li').count() > 0)
                check('counterexample-table-filled', page.locator('#counterexample-table dt').count() >= 3)
                reached = keyboard_reach(page, WORKBENCH_CONTROLS)
                check('keyboard-reaches-workbench-controls', not reached, reached)
                if screenshots:
                    Path(screenshots).mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(Path(screenshots) / 'workbench.png'), full_page=True)
                # Request views: questions, plain reading, drawing and notation state one statement.
                expect(page.locator('#route-line')).to_contain_text('Routes', timeout=30000)
                check('questions-render-with-answers', page.locator('#question-list fieldset').count() == 3
                      and page.locator('#question-list input:checked').count() == 3)
                page.focus('#tab-questions')
                page.keyboard.press('ArrowRight')
                check('tabs-move-with-arrow-keys', page.get_attribute('#tab-reading', 'aria-selected') == 'true'
                      and page.is_visible('#plain-reading') and not page.is_visible('#question-list'))
                check('plain-reading-states-conclusions', 'So it' in (page.text_content('#plain-reading') or ''),
                      (page.text_content('#plain-reading') or '')[:160])
                page.click('#precise-details > summary')
                page.click('#apply-precise')
                expect(page.locator('#precise-status')).to_contain_text('Applied', timeout=30000)
                check('precise-english-applies', True, page.text_content('#precise-status'))
                page.click('#tab-diagram')
                check('diagram-draws-svg', page.locator('#reading-diagram svg .node').count() >= 3,
                      page.locator('#reading-diagram svg .node').count())
                page.click('#tab-notation')
                check('notation-holds-the-exact-statement', page.is_visible('#zal-source')
                      and page.input_value('#zal-source').startswith('Ontology '))
                page.click('#tab-questions')
                page.click('text=A batch of queries over a finite sequence')
                page.click('text=The lower bound of every query')
                expect(page.locator('#route-line')).to_contain_text('Switch to', timeout=30000)
                check('mismatched-answers-do-not-route', 'Does not route' in (page.text_content('#route-line') or ''))
                page.click('#route-line button')
                expect(page.locator('#route-line')).to_contain_text('Routes to', timeout=30000)
                check('switching-goal-keeps-the-answers', page.input_value('#example-select') == 'batch-lower-bounds'
                      and page.is_checked('text=The lower bound of every query'), page.input_value('#example-select'))
                if screenshots:
                    page.screenshot(path=str(Path(screenshots) / 'workbench-questions.png'), full_page=True)
                page.click('#nav-catalogue')
                expect(page.locator('#view-catalogue')).to_be_visible()
                check('catalogue-view-hides-workbench', not page.is_visible('#view-workbench'))
                check('nav-marks-current-view', page.get_attribute('#nav-catalogue', 'aria-current') == 'page')
                expect(page.locator('#unified-status')).to_contain_text(' entries', timeout=60000)
                check('unified-catalogue-loaded', True, page.text_content('#unified-status'))
                rows = page.locator('#unified-list .entry').count()
                check('index-rows-one-page', 0 < rows <= 30, rows)
                strong = page.locator('#unified-list .evidence.strong')
                title = strong.first.get_attribute('title') if strong.count() else ''
                check('established-evidence-states-its-basis',
                      bool(title) and ('rechecked now' in title or 'bound record' in title), title)
                check('show-more-offered-when-truncated', page.is_visible('#unified-more'))
                check('every-row-shows-its-grade', page.locator('#unified-list .entry').count()
                      == page.locator('#unified-list .entry .grade').count())
                check('grade-table-has-every-kind', page.locator('#grade-table tbody tr').count() == 7,
                      page.locator('#grade-table tbody tr').count())
                check('gap-list-renders', page.locator('#gap-list .gap-button').count() > 0)
                page.locator('#gap-list .gap-button').first.click()
                expect(page.locator('#unified-status')).to_contain_text('held back by', timeout=10000)
                check('gap-filters-the-index', True, page.text_content('#unified-status'))
                page.click('#unified-clear')
                matrix_rows = page.locator('#unified-coverage .matrix-row').count()
                check('coverage-matrix-has-seven-categories', matrix_rows == 7, matrix_rows)
                cells = page.locator('#unified-coverage .cell').count()
                check('coverage-matrix-has-75-cells', cells == 75, cells)
                checked = page.locator('#unified-coverage .cell-checked').first
                checked.click()
                expect(page.locator('#unified-status')).to_contain_text('tagged', timeout=10000)
                check('matrix-cell-filters-index', checked.get_attribute('aria-pressed') == 'true', page.text_content('#matrix-inspector'))
                page.click('#unified-clear')
                page.fill('#unified-classes', 'MachineKernel, TargetRV64I')
                page.click('#unified-query')
                expect(page.locator('#unified-status')).to_contain_text('matching the ZAL classification', timeout=60000)
                titles = page.locator('#unified-list .entry .entry-id').all_text_contents()
                check('class-query-filters-to-rv64i-kernels', bool(titles) and all(t.startswith('kernel:') and t.endswith('-rv64i') for t in titles),
                      titles[:5])
                page.fill('#unified-classes', 'NoSuchClass')
                page.click('#unified-query')
                expect(page.locator('#unified-status')).to_contain_text('Unknown class names', timeout=60000)
                check('unknown-class-is-reported-not-false', True, page.text_content('#unified-status'))
                page.click('#unified-clear')
                reached = keyboard_reach(page, CATALOGUE_CONTROLS)
                check('keyboard-reaches-catalogue-controls', not reached, reached)
                outline = page.evaluate("(() => { const n=document.getElementById('unified-query'); n.focus(); "
                                        "const s=getComputedStyle(n); return s.outlineStyle + ' ' + s.outlineWidth; })()")
                check('focus-outline-visible', 'none' not in outline and not outline.endswith(' 0px'), outline)
                if screenshots:
                    page.evaluate('window.scrollTo(0, 0)')
                    page.screenshot(path=str(Path(screenshots) / 'catalogue.png'), full_page=True)
                page.click('#nav-evidence')
                expect(page.locator('#view-evidence')).to_be_visible()
                check('evidence-view-shows-recipes', page.locator('#catalogue-list .catalogue-card').count() > 0)
                check('defect-log-renders', page.locator('#defect-list .defect').count() > 0
                      and 'records' in (page.text_content('#defect-status') or ''), page.text_content('#defect-status'))
                page.select_option('#defect-filter', 'open')
                statuses = page.locator('#defect-list .defect .status-badge').all_text_contents()
                check('defect-filter-shows-open-records', bool(statuses) and set(statuses) == {'Open'}, statuses)
                if screenshots:
                    page.screenshot(path=str(Path(screenshots) / 'evidence.png'), full_page=True)
                check('no-console-or-page-errors-desktop', not errors, errors[:5])
                dark = browser.new_page(viewport={'width': 1366, 'height': 900}, color_scheme='dark')
                dark_errors = []
                dark.on('pageerror', lambda error: dark_errors.append(str(error)))
                dark.goto(url + '#catalogue')
                expect(dark.locator('#unified-status')).to_contain_text(' entries', timeout=60000)
                background = dark.evaluate("getComputedStyle(document.body).backgroundColor")
                check('dark-scheme-applies', background not in ('rgb(255, 255, 255)', 'rgb(243, 244, 247)'), background)
                check('no-page-errors-dark', not dark_errors, dark_errors[:5])
                if screenshots:
                    dark.screenshot(path=str(Path(screenshots) / 'catalogue-dark.png'), full_page=False)
                mobile = browser.new_page(viewport={'width': 390, 'height': 844}, is_mobile=True)
                mobile_errors = []
                mobile.on('pageerror', lambda error: mobile_errors.append(str(error)))
                mobile.goto(url + '#catalogue')
                expect(mobile.locator('#unified-status')).to_contain_text(' entries', timeout=60000)
                overflow = mobile.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                check('no-horizontal-overflow-at-390px-catalogue', overflow <= 1, overflow)
                if screenshots:
                    mobile.screenshot(path=str(Path(screenshots) / 'mobile-catalogue.png'), full_page=False)
                mobile.goto(url + '#workbench')
                expect(mobile.locator('#start-search')).to_be_enabled(timeout=30000)
                overflow = mobile.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                check('no-horizontal-overflow-at-390px-workbench', overflow <= 1, overflow)
                check('no-page-errors-mobile', not mobile_errors, mobile_errors[:5])
                if screenshots:
                    mobile.screenshot(path=str(Path(screenshots) / 'mobile-workbench.png'), full_page=False)
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    report = {'schema': 'zeno-fcis/workbench-browser-check/1', 'status': 'passed' if not problems else 'failed',
              'engine': 'chromium (Playwright, headless)', 'viewports': ['1366x900 light', '1366x900 dark', '390x844 mobile'],
              'checks': checks, 'failed': problems, 'authority': 'none',
              'scope': 'One browser engine on one host. Not cross-browser, assistive-technology or visual-regression '
                       'qualification.'}
    return (0 if not problems else 1), report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', required=True, help='new file for the JSON report')
    parser.add_argument('--screenshots', help='directory for screenshots (created if missing)')
    args = parser.parse_args(argv)
    code, report = run(args.out, args.screenshots)
    with open(args.out, 'x') as handle:
        handle.write(json.dumps(report, indent=1, sort_keys=True) + '\n')
    print(json.dumps({'status': report['status'], 'failed': report.get('failed', [])}))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
