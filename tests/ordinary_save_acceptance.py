"""Offline browser acceptance for ordinary saves; synthetic events only.
Android bridge is an emulation; desktop transport is a controllable test double.
Optional --binary executes the actual Go loopback application with temporary data.
"""
import argparse, json, os, pathlib, re, socket, subprocess, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright, expect
parser=argparse.ArgumentParser()
parser.add_argument('--chromium', required=True)
parser.add_argument('--binary', type=pathlib.Path)
parser.add_argument('--case',choices=['all','android','desktop','go'],default='all')
args=parser.parse_args()
ROOT=pathlib.Path(__file__).resolve().parents[1]
FIXTURE={"v":1,"eventName":"SYNTHETISCH – Save QA","setupDone":True,
 "createdAt":1,"startCash":{"1000":2},"articles":[{"id":1,"name":"Marke","price":200,
 "refund":200,"stock":30,"active":True,"packs":[]}],"log":[],"cart":[],"costs":[],"nextId":2}
FIXTURE_JSON=json.dumps(FIXTURE,ensure_ascii=False)
def ready(page):
    expect(page.locator('html')).to_have_class(re.compile(r'\bready\b'))
    expect(page.locator('#top .tot b')).to_have_text('20,00 €')
def click(page, act, **attrs):
    sel='[data-act="%s"]'%act+''.join('[data-%s="%s"]'%(k,v) for k,v in attrs.items())
    page.locator(sel).click()
def cart_qty(page,n):
    expect(page.locator('.tile .badge')).to_have_text(str(n))
def no_warning(page):
    expect(page.locator('.saveerr')).to_have_count(0,timeout=1500)
def warning(page):
    expect(page.locator('.saveerr')).to_contain_text('Speichern fehlgeschlagen',timeout=1500)
def assert_snapshot(s, qty, books, cash):
    assert len(s['log'])==books, s
    assert (s['cart'][0]['qty'] if s['cart'] else 0)==qty,s
    # Independently computed expected cash from the captured physical cash pieces.
    computed=sum(int(k)*n for k,n in s['startCash'].items())
    for tx in s['log']:
        if not tx.get('voided'):
            computed+=sum(int(k)*n for k,n in tx.get('cashIn',{}).items())
            computed-=sum(int(k)*n for k,n in tx.get('cashOut',{}).items())
    assert computed==cash,(computed,cash)
def errors_from(page):
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    return errors
def wait_for_file(path, expected):
    for _ in range(100):
        try:
            v=json.loads(path.read_text(encoding='utf-8'))
            if v==expected:return
        except (OSError,ValueError):pass
        time.sleep(.05)
    raise AssertionError('Expected complete disk snapshot not found')
url=(ROOT/'build/index.html').as_uri()
with sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=args.chromium,headless=True,args=['--disable-dev-shm-usage','--no-sandbox'])
    if args.case in ('all','android'):
        # Emulated Android bridge: throw during actual checkout, not merely cart editing.
        ctx=browser.new_context(viewport={'width':393,'height':740},offline=True)
        ctx.add_init_script('window.qa={data:'+json.dumps(FIXTURE_JSON)+',mode:"ok",calls:[],exported:null};'+"""
           window.KasseAndroid={theme:()=> 'dark',load:()=>qa.data,save:(s)=>{
             qa.calls.push(JSON.parse(s));
             if(qa.mode==='throw')throw Error('synthetic save exception');
             if(qa.mode==='false')return false;
             qa.data=s;return true;
           },saveFile:(n,m,s)=>{qa.exported=s;}};
        """)
        p=ctx.new_page();errors=errors_from(p);p.goto(url);ready(p)
        click(p,'add',id=1);cart_qty(p,1)
        p.wait_for_function('JSON.parse(qa.data).cart.length===1')
        click(p,'checkout');click(p,'payExact');p.evaluate("qa.mode='throw'")
        click(p,'payOk');warning(p)
        expect(p.locator('#top .tot b')).to_have_text('22,00 €')
        expect(p.locator('[data-act=checkout]')).to_be_disabled()
        assert_snapshot(p.evaluate('JSON.parse(qa.data)'),1,0,2000)
        click(p,'tab',tab='bericht');click(p,'exportJson')
        unsaved=p.evaluate('JSON.parse(qa.exported)');assert_snapshot(unsaved,0,1,2200)
        assert unsaved['log'][0]['flow']==200 and unsaved['log'][0]['diff']==0
        assert not errors,errors
        print('PASS Android bridge: thrown ordinary-booking save shows error, in-memory booking stays exportable, no duplicate or page error.',flush=True)
        p.evaluate("qa.mode='ok'");click(p,'tab',tab='kasse');click(p,'add',id=1)
        p.wait_for_function('JSON.parse(qa.data).log.length===1')
        no_warning(p);assert_snapshot(p.evaluate('JSON.parse(qa.data)'),1,1,2200)
        print('PASS Android bridge: next successful snapshot persists booking once and clears warning.',flush=True)
        p.evaluate("qa.mode='false'");click(p,'clearCart');warning(p)
        assert_snapshot(p.evaluate('JSON.parse(qa.data)'),1,1,2200)
        p.evaluate("qa.mode='ok'");click(p,'add',id=1)
        p.wait_for_function('qa.calls.length>=5')
        no_warning(p);assert_snapshot(p.evaluate('JSON.parse(qa.data)'),1,1,2200)
        assert not errors,errors
        print('PASS Android bridge: false return keeps warning until a later successful snapshot.',flush=True)
        ctx.close()
    if args.case in ('all','desktop'):
        # Controlled desktop transport: first outstanding save fails; newer snapshot queued.
        ctx=browser.new_context(viewport={'width':1280,'height':800},offline=True)
        ctx.add_init_script('window.qa={data:'+json.dumps(FIXTURE_JSON)+',pending:[],seen:[]};'+"""
          window.KASSE_DESKTOP={token:'synthetic'};
          window.fetch=(url,opt={})=>{
            if(url==='/api/state' && opt.method==='POST'){
              const snapshot=JSON.parse(opt.body);qa.seen.push(snapshot);
              return new Promise(resolve=>qa.pending.push({snapshot,resolve}));
            }
            if(url==='/api/state')return Promise.resolve(new Response(qa.data,{status:200}));
            return Promise.resolve(new Response(null,{status:200}));
          };
          qa.complete=ok=>{const req=qa.pending.shift();if(ok)qa.data=JSON.stringify(req.snapshot);
            req.resolve(new Response(null,{status:ok?200:500}));};
        """)
        p=ctx.new_page();errors=errors_from(p);p.goto(url);ready(p)
        # Force both commits before first transport completion; capture exact snapshot quantities.
        click(p,'add',id=1);p.wait_for_function('qa.pending.length===1')
        click(p,'add',id=1);cart_qty(p,2)
        assert p.evaluate('qa.seen.length')==1
        p.evaluate('qa.complete(false)');warning(p)
        p.wait_for_function('qa.pending.length===1 && qa.seen.length===2')
        assert [s['cart'][0]['qty'] for s in p.evaluate('qa.seen')]==[1,2]
        p.evaluate('qa.complete(true)')
        no_warning(p);assert_snapshot(p.evaluate('JSON.parse(qa.data)'),2,0,2000)
        print('PASS desktop queue: failed older write followed by successful newer write clears banner; latest payload exact.',flush=True)
        click(p,'add',id=1);p.wait_for_function('qa.pending.length===1')
        click(p,'add',id=1);cart_qty(p,4)
        p.evaluate('qa.complete(true)')
        p.wait_for_function('qa.pending.length===1 && qa.seen.length===4')
        p.evaluate('qa.complete(false)');warning(p)
        assert_snapshot(p.evaluate('JSON.parse(qa.data)'),3,0,2000)
        click(p,'clearCart');p.wait_for_function('qa.pending.length===1')
        p.evaluate('qa.complete(true)');no_warning(p)
        assert_snapshot(p.evaluate('JSON.parse(qa.data)'),0,0,2000)
        assert not errors,errors
        print('PASS desktop queue: later failure remains visible; subsequent complete snapshot restores durable state.',flush=True)
        ctx.close()
    # Actual Go application on its own test files; do not use production data paths.
    if args.binary and args.case in ('all','go'):
        test_url='http://127.0.0.1:47650/'
        with socket.socket() as guard:
            guard.settimeout(.3)
            if guard.connect_ex(('127.0.0.1',47650))==0:
                raise RuntimeError('QA port occupied; refusing to use existing service')
        with tempfile.TemporaryDirectory(prefix='kasse-save-qa-') as td:
            main=pathlib.Path(td)/'Kasse-Daten.json'; bak=main.with_name('Kasse-Daten.bak.json')
            main.write_text(FIXTURE_JSON,encoding='utf-8')
            proc=subprocess.Popen([str(args.binary.resolve())],env={**os.environ,'KASSE_DATA':str(main)},stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            try:
                for _ in range(100):
                    if proc.poll() is not None:raise RuntimeError('Own Go QA process exited')
                    try:
                        with urllib.request.urlopen(test_url,timeout=.5) as res:
                            if res.status==200:break
                    except Exception:time.sleep(.05)
                else:raise RuntimeError('Own Go QA process did not start')
                ctx=browser.new_context(viewport={'width':1280,'height':800})
                ctx.route('**/*',lambda route:route.continue_() if route.request.url.startswith(test_url) or route.request.url.startswith(('data:','blob:')) else route.abort())
                p=ctx.new_page();errors=errors_from(p);p.goto(test_url);ready(p)
                # Simulated storage failure: a disposable directory blocks the backup destination.
                bak.mkdir()
                click(p,'add',id=1);warning(p)
                assert json.loads(main.read_text(encoding='utf-8'))==FIXTURE
                bak.rmdir()
                click(p,'add',id=1);no_warning(p)
                expected={**FIXTURE,'cart':[{'articleId':1,'qty':2,'kind':'sale'}]}
                wait_for_file(main,expected);wait_for_file(bak,FIXTURE)
                click(p,'checkout');click(p,'payExact');click(p,'payOk')
                expect(p.locator('#top .tot b')).to_have_text('24,00 €')
                for _ in range(100):
                    try:
                        actual=json.loads(main.read_text())
                        if len(actual['log'])==1:break
                    except (OSError,ValueError):pass
                    time.sleep(.05)
                assert_snapshot(actual,0,1,2400);wait_for_file(bak,expected)
                assert not errors,errors
                p.reload();expect(p.locator('#top .tot b')).to_have_text('24,00 €')
                assert_snapshot(json.loads(main.read_text()),0,1,2400)
                assert not errors,errors
                print('PASS actual Go+Chromium: failed publication retains prior bytes; retry persists full snapshot; exact 24 EUR booking and previous backup survive reload.',flush=True)
                ctx.close()
            finally:
                if proc.poll() is None:proc.terminate();proc.wait(timeout=10)
    browser.close()
print('PASS ordinary-save acceptance; synthetic data only.')
