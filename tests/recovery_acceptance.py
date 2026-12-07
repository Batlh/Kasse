"""Synthetic Chromium recovery regression. Android bridge is emulated, no device install."""
import argparse, functools, http.server, io, json, pathlib, threading, zipfile
from playwright.sync_api import sync_playwright, expect
p=argparse.ArgumentParser()
p.add_argument('--chromium',required=True)
p.add_argument('--fixture-zip',required=True,type=pathlib.Path)
p.add_argument('--output',required=True,type=pathlib.Path)
a=p.parse_args()
out=a.output.resolve();out.mkdir(parents=True,exist_ok=False)
with zipfile.ZipFile(a.fixture_zip) as z,zipfile.ZipFile(io.BytesIO(z.read('Kasse-Event-Acceptance-20261205.zip'))) as f:
    payload=f.read('ui-evidence/02-sicherung-final.json')
fixture=json.loads(payload)
root=pathlib.Path(__file__).resolve().parents[1]/'build'
handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(root))
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:%s/index.html' % server.server_port
errors=[]
def choose(page, data):
    with page.expect_file_chooser() as chooser:
        page.locator('#recoveryImport').click()
    chooser.value.set_files(dict(name='Sicherung.json', mimeType='application/json', buffer=data))
def recovery(page):
    expect(page.locator('#main [role=alert] h2')).to_have_text('Speicherfehler')
    expect(page.locator('#nav button')).to_have_count(0)
    expect(page.locator('#recoveryImport')).to_be_enabled()
def confirm(page,v=1):
    expect(page.locator('#dialog h2')).to_have_text('Sicherung laden?')
    expect(page.locator('#dialog button:focus')).to_have_text('Abbrechen')
    page.locator('[data-act=dlg][data-v="%s"]'%v).click()
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=a.chromium,headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    ctx=browser.new_context(viewport={'width':393,'height':740},is_mobile=True,has_touch=True)
    ctx.add_init_script("""window.qa={data:'null',writes:0,restores:0,fail:false,throw:false};
    window.KasseAndroid={theme:()=> 'dark',load:()=>qa.data,save:(s)=>{qa.writes++;qa.data=s;return true;},
    restore:(s)=>{qa.restores++;if(qa.throw)throw Error('synthetic bridge failure');if(qa.fail)return false;qa.data=s;return true;}};""")
    page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url)
    recovery(page)
    assert page.locator('#main .page').evaluate('e=>parseFloat(getComputedStyle(e).paddingLeft)')>0
    page.screenshot(path=str(out/'recovery-mobile.png'))
    choose(page,b'{truncated');expect(page.locator('#recoveryMessage')).to_contain_text('nicht lesen')
    choose(page,b'{}');expect(page.locator('#recoveryMessage')).to_contain_text('keine Sicherung')
    malformed=dict(fixture,log=[None])
    choose(page,json.dumps(malformed).encode());expect(page.locator('#recoveryMessage')).to_contain_text('ungültige Kassendaten')
    malformed=dict(fixture,cart={})
    choose(page,json.dumps(malformed).encode());expect(page.locator('#recoveryMessage')).to_contain_text('ungültige Kassendaten')
    assert page.evaluate('qa.restores===0 && qa.writes===0 && qa.data==="null"')
    print('1. Malformed/truncated/invalid nested files rejected without write; padded mobile recovery.')
    choose(page,payload);confirm(page,0);recovery(page)
    assert page.evaluate('qa.restores===0 && qa.writes===0 && qa.data==="null"')
    print('2. Cancel focused by default; cancellation leaves both snapshot and screen.')
    page.evaluate('qa.fail=true');choose(page,payload);confirm(page)
    expect(page.locator('#recoveryMessage')).to_contain_text('nicht möglich');recovery(page)
    assert page.evaluate('qa.restores===1 && qa.writes===0 && qa.data==="null"')
    page.evaluate('qa.fail=false;qa.throw=true');choose(page,payload);confirm(page)
    expect(page.locator('#recoveryMessage')).to_contain_text('nicht möglich');recovery(page)
    assert page.evaluate('qa.restores===2 && qa.writes===0 && qa.data==="null"')
    print('3. Failed write and throwing bridge keep recovery active, permit retry.')
    page.evaluate('qa.throw=false');choose(page,b'\xef\xbb\xbf'+payload);confirm(page)
    expect(page.locator('#top .tot b')).to_have_text('217,00 €')
    expect(page.locator('#nav button')).to_have_count(5)
    assert page.evaluate('JSON.parse(qa.data)')==fixture
    assert page.evaluate('qa.restores===3 && qa.writes===0')
    print('4. Confirmed UTF-8/BOM export restores exact records and renders €217, no regular save.')
    page.locator('[data-act=tab][data-tab=bericht]').click()
    expect(page.locator('#main h1')).to_have_text('Bericht')
    page.screenshot(path=str(out/'recovered-mobile-report.png'))
    ctx.close()
    # Actual browser localStorage: recovery refuses a concurrently repaired snapshot.
    ctx=browser.new_context(viewport={'width':1000,'height':750})
    ctx.add_init_script("if (localStorage.getItem('kasse')===null) localStorage.setItem('kasse','{broken');")
    page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url);recovery(page)
    choose(page,payload)
    page.evaluate('(value)=>localStorage.setItem("kasse", value)',payload.decode())
    confirm(page);expect(page.locator('#recoveryMessage')).to_contain_text('nicht möglich');recovery(page)
    assert json.loads(page.evaluate('localStorage.getItem("kasse")'))==fixture
    page.locator('#retryLoad').click();expect(page.locator('#top .tot b')).to_have_text('217,00 €')
    print('5. Browser restore refuses newly readable storage, Retry loads existing data.')
    page.evaluate('localStorage.setItem("kasse","{broken");');page.reload();recovery(page)
    choose(page,payload);confirm(page);expect(page.locator('#top .tot b')).to_have_text('217,00 €')
    page.reload();expect(page.locator('#top .tot b')).to_have_text('217,00 €')
    assert json.loads(page.evaluate('localStorage.getItem("kasse")'))==fixture
    print('6. Actual localStorage recovery persists through restart.')
    assert not errors,errors
    browser.close()
server.shutdown()
print('PASS: 6 synthetic browser scenarios; no page errors.')
