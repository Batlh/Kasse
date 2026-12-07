"""Synthetic actual Go-loopback / Chromium and emulated Android-JS bridge acceptance.
No real user data, no device install, no Windows GUI or native WebView claim.
Usage: python tests/native_acceptance.py --binary build/Kasse-QA-linux --chromium /path --fixture-zip previous.zip --output build/native-results
"""
import argparse, json, os, pathlib, re, subprocess, time, urllib.request, zipfile
from playwright.sync_api import sync_playwright, expect
P=argparse.ArgumentParser()
P.add_argument('--binary',required=True,type=pathlib.Path)
P.add_argument('--chromium',required=True)
P.add_argument('--fixture-zip',required=True,type=pathlib.Path)
P.add_argument('--output',required=True,type=pathlib.Path)
a=P.parse_args(); out=a.output.resolve(); out.mkdir(parents=True,exist_ok=False)
url='http://127.0.0.1:47650/'
main=out/'Kasse-Daten.json'; bak=out/'Kasse-Daten.bak.json'
with zipfile.ZipFile(a.fixture_zip) as z:
    mid=out/'mobile-mid.json'; final=out/'mobile-final.json'
    mid.write_bytes(z.read('ui-evidence/01-sicherung-nach-rueckgabe.json'))
    final.write_bytes(z.read('ui-evidence/02-sicherung-final.json'))
mid_obj=json.loads(mid.read_text()); final_obj=json.loads(final.read_text())
log=[]; errors=[]
def record(s): print(s,flush=True); log.append(s)
def wait_for_state(path,obj):
    for _ in range(100):
        try:
            if json.loads(path.read_text())==obj:return
        except Exception:pass
        time.sleep(.05)
    raise AssertionError(f'Unexpected state at {path.name}')
def choose(page, path, confirm=True):
    with page.expect_file_chooser() as f:
        page.locator('[data-act="importFile"]').click()
    f.value.set_files(str(path))
    expect(page.locator('#dialog h2')).to_have_text('Sicherung laden?')
    page.locator('[data-act="dlg"][data-v="%d"]'%(1 if confirm else 0)).click()
def report(page): page.locator('[data-act="tab"][data-tab="bericht"]').click()
def cash(page, expected): expect(page.locator('#top .tot b')).to_have_text(expected)
def ready(page): expect(page.locator('html')).to_have_class(re.compile(r'\bready\b'))
# Refuse to attach to an unrelated service if fixed production port is occupied.
try:
    urllib.request.urlopen(url,timeout=.3)
    raise RuntimeError('QA port occupied; refusing to use existing instance')
except urllib.error.URLError:pass
with (out/'go-server.log').open('w') as server_log:
    proc=subprocess.Popen([str(a.binary.resolve())],env={**os.environ,'KASSE_DATA':str(main)},stdout=server_log,stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if proc.poll() is not None:raise RuntimeError('Go QA instance exited')
            try:
                with urllib.request.urlopen(url,timeout=.5) as response:
                    if response.status==200:break
            except urllib.error.URLError:time.sleep(.05)
        else:raise RuntimeError('Go QA instance did not become ready')
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=a.chromium,headless=True,args=['--disable-dev-shm-usage','--no-sandbox'])
            ctx=browser.new_context(viewport={'width':1280,'height':800},accept_downloads=True)
            ctx.route('**/*', lambda r:r.continue_() if r.request.url.startswith(url) or r.request.url.startswith(('data:','blob:')) else r.abort())
            page=ctx.new_page(); page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url);ready(page)
            expect(page.locator('#sheet h2')).to_have_text('Neue Kasse')
            choose(page,mid,False); assert not main.exists()
            choose(page,mid);cash(page,'187,00 €');wait_for_state(main,mid_obj)
            record('1. Actual Go server: prior mobile fixture imported, cancelled import unchanged, disk snapshot exact.')
            report(page);choose(page,final);cash(page,'217,00 €');wait_for_state(main,final_obj);wait_for_state(bak,mid_obj)
            record('2. Actual Go server: second event saved, backup retains previous fixture.')
            report(page)
            with page.expect_download() as dl:page.locator('[data-act="exportJson"]').click()
            exported=out/'desktop-export.json';dl.value.save_as(str(exported));assert json.loads(exported.read_text())==final_obj
            page.reload();ready(page);cash(page,'217,00 €');wait_for_state(main,final_obj)
            record('3. Actual Go server: UI download and reload reproduce exact 217 € event.')
            # Transfer exported JSON into an emulated Android Javascript bridge.
            mobile=browser.new_context(viewport={'width':393,'height':740},is_mobile=True,has_touch=True)
            mobile.add_init_script('''window.qa = { data: '', exports: [] }; window.KasseAndroid={theme:()=> 'dark',load:()=>qa.data,save:(s)=>{qa.data=s;return true;},saveFile:(n,m,s)=>{qa.exports.push([n,m,s]);window.kasseFileSaved(true);}};''')
            mob=mobile.new_page();mob.on('pageerror',lambda e:errors.append(str(e)))
            mob.goto((pathlib.Path(__file__).resolve().parents[1]/'build/index.html').as_uri());ready(mob)
            choose(mob,exported);cash(mob,'217,00 €');assert mob.evaluate('JSON.parse(qa.data)')==final_obj
            report(mob);mob.locator('[data-act="exportJson"]').click(); data=mob.evaluate('qa.exports[0]');assert data[1]=='application/json' and json.loads(data[2])==final_obj
            record('4. Emulated Android JS bridge: Windows export imported; save and saveFile payloads exact. Not native WebView/file picker.')
            mobile.close()
            # Only corrupt explicitly disposable copies, and assert no silent replacement.
            main.write_text('{truncated');page.reload();ready(page);cash(page,'187,00 €');assert main.read_text()=='{truncated'
            record('5. Actual Go server: corrupt primary recovers backup, original bytes preserved.')
            bak.write_text('{}');page.reload();ready(page);expect(page.locator('#main [role="alert"] h2')).to_have_text('Speicherfehler');assert page.locator('#nav button').count()==0
            assert main.read_text()=='{truncated' and bak.read_text()=='{}'
            page.screenshot(path=str(out/'recovery-ui.png'))
            record('6. Actual Go server: two unusable snapshots produce explicit read error, no empty event or write.')
            reject=out/'bad-recovery.json';reject.write_text('{}')
            with page.expect_file_chooser() as picker:page.locator('#recoveryImport').click()
            picker.value.set_files(str(reject))
            expect(page.locator('#recoveryMessage')).to_contain_text('keine Sicherung')
            choose(page,final,False);assert main.read_text()=='{truncated' and bak.read_text()=='{}'
            record('7. Actual Go server: invalid import and cancellation keep both damaged snapshots unchanged.')
            with page.expect_file_chooser() as picker:page.locator('#recoveryImport').click()
            picker.value.set_files(str(final))
            expect(page.locator('#dialog h2')).to_have_text('Sicherung laden?')
            bak.write_bytes(mid.read_bytes())
            page.locator('[data-act="dlg"][data-v="1"]').click()
            expect(page.locator('#recoveryMessage')).to_contain_text('nicht möglich')
            assert main.read_text()=='{truncated' and bak.read_bytes()==mid.read_bytes()
            record('8. Actual Go server: newly valid backup blocks recovery; both snapshots remain unchanged.')
            bak.write_text('{}')
            choose(page,final);cash(page,'217,00 €');wait_for_state(main,final_obj)
            assert bak.read_text()=='{}'
            page.reload();ready(page);cash(page,'217,00 €')
            record('9. Actual Go server: confirmed recovery restores exact export and reload succeeds; backup untouched.')
            assert not errors,errors
            browser.close()
    finally:
        if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
        (out/'native-results.log').write_text('\n'.join(log)+'\nPage errors: '+repr(errors)+'\n',encoding='utf8')
