"""Optional end-to-end verification: pip install playwright; point FOLIO_TEST_CHROMIUM at a local browser."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os, sys, threading
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright, expect
from folioferry.__main__ import sample
from folioferry.localui import server

def flow():
    root = Path(__file__).resolve().parents[1]
    shots = Path(os.environ.get('FOLIO_SCREENSHOTS', root / 'docs' / 'screens'))
    shots.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        desk = sample(Path(tmp))
        http, url = server(desk)
        t = threading.Thread(target=http.serve_forever, daemon=True)
        t.start()
        try:
            browser = pw.chromium.launch(executable_path=os.environ.get('FOLIO_TEST_CHROMIUM') or None)
            page = browser.new_page(viewport={'width': 1280, 'height': 850})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(url)
            expect(page.get_by_role('heading', name='Incoming')).to_be_visible()
            expect(page.locator('#rows tr')).to_have_count(7)
            page.get_by_role('checkbox', name='Select invoice-1048.pdf').check()
            # Read the actual composited colors of meaningful text/control states.
            contrast = page.evaluate(r"""() => {
              const selectors=['header strong','.product','.rail .eyebrow','nav button[aria-current]','#go-rules','.railfoot p','#folder','#fullpath','.count','th:not(.check)','.filename','.destination','.state.blocked','.state.ready','tr:has(td input:checked) .filename','#review'];
              const parse=s=>s.match(/[\d.]+/g).map(Number);
              const lum=stuff=>stuff.slice(0,3).map(x=>x/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
              const out={};
              for(const sel of selectors){
                const e=document.querySelector(sel),fg=parse(getComputedStyle(e).color);
                let par=e,bg;
                while(par){
                  bg=parse(getComputedStyle(par).backgroundColor);
                  if(bg.length===3||bg[3]===1)break;
                  par=par.parentElement;
                }
                const a=lum(fg),b=lum(bg);
                out[sel]=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
              }
              return out;
            }""")
            assert all(v>=4.5 for v in contrast.values()), contrast
            print("Computed text contrast: minimum", round(min(contrast.values()),2), "over", len(contrast), "meaningful states")
            assert page.locator('tr:has(td input:checked)').evaluate('e=>getComputedStyle(e).backgroundColor')=='rgb(228, 239, 255)'
            assert page.locator('#review').evaluate('e=>getComputedStyle(e).backgroundColor')=='rgb(20, 91, 176)'
            page.screenshot(path=str(shots / '01-intake-desktop.png'), full_page=True)
            page.get_by_role('button', name='invoice-1048.pdf', exact=True).click()
            expect(page.locator('#route-details')).to_contain_text('Reading desk')
            page.get_by_role('searchbox').fill('Kitchen')
            expect(page.locator('#rows tr')).to_have_count(1)
            expect(page.locator('#selected')).to_have_text('1 selected across this preview')
            page.get_by_role('searchbox').fill('')
            page.get_by_role('combobox').select_option('blocked')
            expect(page.locator('#rows tr')).to_have_count(1)
            page.get_by_role('button', name='handbook.pdf', exact=True).click()
            expect(page.locator('#route-details')).to_contain_text('already exists')
            page.get_by_role('combobox').select_option('all')
            page.get_by_role('button', name='Review moves').click()
            expect(page.locator('dialog')).to_be_visible()
            page.keyboard.press('Escape')
            expect(page.locator('dialog')).not_to_be_visible()
            assert (desk.root / 'invoice-1048.pdf').is_file()
            page.get_by_role('button', name='Review moves').click()
            page.get_by_role('button', name='Move selected files', exact=True).click()
            expect(page.get_by_role('heading', name='Batch receipt')).to_be_visible()
            assert not (desk.root / 'invoice-1048.pdf').exists()
            page.get_by_role('button', name='Undo confirmed moves').click()
            page.get_by_role('button', name='Return files', exact=True).click()
            expect(page.locator('#notice')).to_contain_text('Original paths restored')
            assert (desk.root / 'invoice-1048.pdf').is_file()
            page.screenshot(path=str(shots / '02-receipt.png'), full_page=True)
            page.get_by_role('button', name='Routing rules', exact=True).click()
            expect(page.locator("fieldset")).to_have_count(4)
            page.screenshot(path=str(shots / "05-rule-editor.png"), full_page=True)
            page.get_by_role('button', name='Add rule').click()
            fld = page.locator('fieldset').last
            fld.get_by_label('Rule name').fill('Draft notes')
            fld.get_by_label('Destination folder').fill('../No')
            page.get_by_role('button', name='Save rules').click()
            expect(page.locator('#notice')).to_have_class('bad')
            fld.get_by_label('Destination folder').fill('Drafts')
            page.get_by_role('button', name='Save rules').click()
            expect(page.locator('#notice')).to_have_text('Rules saved. Review the new preview.')
            expect(page.get_by_role('row').filter(has_text='Kitchen notes.txt')).to_contain_text('Drafts/Kitchen notes.txt')
            page.get_by_role('checkbox', name='Select Kitchen notes.txt').check()
            (desk.root / 'new.pdf').write_bytes(b'fake')
            page.get_by_role('button', name='Review moves').click()
            page.get_by_role('button', name='Move selected files').click()
            expect(page.locator('#notice')).to_contain_text('stale')
            assert (desk.root / 'Kitchen notes.txt').exists()
            page.get_by_role('button', name='Routing rules', exact=True).click()
            page.get_by_role('button', name='Move earlier').last.click()
            expect(page.locator('fieldset').nth(3).get_by_label('Rule name')).to_have_value('Draft notes')
            page.get_by_role('button', name='Save rules').click()
            expect(page.locator('#notice')).to_contain_text('Rules saved')
            page.get_by_role('button', name='Routing rules', exact=True).click()
            page.get_by_text('Templates & rule exchange', exact=True).click()
            with page.expect_download() as d:
                page.get_by_role('button', name='Export rules').click()
            assert d.value.suggested_filename == 'folioferry-rules.json'
            page.locator('#import').set_input_files({'name': 'office.json', 'mimeType': 'application/json', 'buffer': b'[{"title":"Only notes","patterns":["*.txt"],"folder":"Notes","filename":"{name}"}]'})
            expect(page.locator('#notice')).to_contain_text('Loaded into editor')
            expect(page.locator('fieldset')).to_have_count(1)
            page.reload()
            expect(page.locator('#rows tr')).to_have_count(8)
            page.get_by_role('button', name='Routing rules', exact=True).click()
            expect(page.locator('fieldset')).to_have_count(5)
            for i in range(64):
                (desk.root / ('long-project-name-' + str(i) + '-with-revisions-' + 'j' * 85 + '.pdf')).write_bytes(b'synthetic')
            page.get_by_role('button', name='Intake', exact=True).click()
            page.get_by_role('button', name='Refresh preview').click()
            expect(page.locator('#rows tr')).to_have_count(50)
            page.get_by_role('button', name='Next page').click()
            expect(page.locator('#page')).to_have_text('Page 2 / 2')
            page.get_by_label('Select all ready files on this page').check()
            assert 0 < int(page.locator('#selected').inner_text().split()[0]) < 50
            page.get_by_role('button', name='Review moves').click()
            expect(page.locator('dialog li').first).to_be_visible()
            page.keyboard.press('Escape')
            page.get_by_role('button', name='Refresh preview').click()
            page.get_by_role('searchbox').fill('missing-file')
            expect(page.locator('#rows')).to_contain_text('No files match')
            page.get_by_role('searchbox').fill('')
            expect(page.locator('#rows tr')).to_have_count(50)
            for wh in [(320, 680), (390, 844), (744, 850), (768, 900), (1280, 850)]:
                page.set_viewport_size({'width': wh[0], 'height': wh[1]})
                for section in ('Routing rules', 'Move history', 'Intake'):
                    page.get_by_role('button', name=section, exact=True).click()
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (wh, section, 'horizontal overflow')
                if wh[0] == 390:
                    page.get_by_role('combobox').select_option('blocked')
                    page.get_by_role('button', name='handbook.pdf', exact=True).click()
                    page.screenshot(path=str(shots / '03-mobile-conflict.png'), full_page=True)
                    page.get_by_role('combobox').select_option('all')
            assert not errors, errors
            print('PASS real Chromium', browser.version, 'UI workflows: filters, selection, modal cancel/apply, history/undo, rules edits/import/export/reorder, stale plan, pagination, empty results; 3 sections at 5 widths. No JS page errors.')
            browser.close()
        finally:
            http.shutdown()
            t.join()
            http.server_close()
if __name__ == '__main__':
    flow()
