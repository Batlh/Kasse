"""Disposable offline browser acceptance of shared Kasse UI; no live records.
Run after python3 tools/bundle.py: python3 tests/event_acceptance.py --output /path/to/new/output
Requires Python Playwright and Chromium. Real Android/WebView and Windows/Go still need device QA.
"""
import argparse, csv, io, json, os, pathlib, re, shutil
from playwright.sync_api import sync_playwright, expect

ROOT = pathlib.Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--output', type=pathlib.Path, required=True)
p.add_argument('--chromium', default=shutil.which('chromium'))
a = p.parse_args()
out = a.output.resolve()
out.mkdir(parents=True, exist_ok=False)
report = []
errors = []
URL = (ROOT/'build/index.html').resolve().as_uri()
def log(msg):
    print(msg, flush=True)
    report.append(msg)
def button(page, act, **args):
    sel = '[data-act="%s"]'%act + ''.join('[data-%s="%s"]'%(k,v) for k,v in args.items())
    return page.locator(sel)
def click(page, act, **args):
    button(page,act,**args).click()
def dialog(page): click(page,'dlg',v=1)
def tab(page,t): click(page,'tab',tab=t)
def state(page):
    return page.evaluate("JSON.parse(localStorage.getItem('kasse'))")
def totals(page):
    return page.evaluate("KasseCore.derive(JSON.parse(localStorage.getItem('kasse')))")
def cash(page, expected):
    expect(page.locator('#top .tot b')).to_have_text(f"{expected//100},{expected%100:02d} €")
    assert totals(page)['cashTotal']==expected
def snapshot(page, name):
    page.screenshot(path=str(out/(name+'.png')), full_page=True)
def pay_in(page, notes):
    click(page,'paySide',s='in')
    for denom,n in notes.items():
        for _ in range(n): click(page,'payTap',d=denom)
def pay_out_manual(page, notes):
    click(page,'paySide',s='out')
    while page.locator('[data-act="payUn"][data-side="out"]').count():
        page.locator('[data-act="payUn"][data-side="out"]').first.click()
    for denom,n in notes.items():
        for _ in range(n): click(page,'payTap',d=denom)
def add_article(page,name,price,stock=None,refund=None):
    click(page,'artNew')
    page.locator('#fName').fill(name)
    page.locator('#fPrice').fill(price)
    if stock is not None: page.locator('#fStock').fill(str(stock))
    if refund is not None:
        page.locator('#fRefOn').check()
        page.locator('#fRefund').fill(refund)
        page.locator('#fPacks').fill('5, 10')
    click(page,'artSave')
def download(page,act,path):
    with page.expect_download() as d:
        click(page,act)
    d.value.save_as(str(path))
def restore(page,path,confirm=True):
    # Actual file-picker button -> intercepted picker -> actual file contents.
    with page.expect_file_chooser() as f: click(page,'importFile')
    f.value.set_files(str(path))
    expect(page.locator('#dialog h2')).to_have_text('Sicherung laden?')
    click(page,'dlg',v=1 if confirm else 0)
def get_page(context):
    page=context.new_page()
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.goto(URL)
    expect(page.locator('html')).to_have_class(re.compile(r'\bready\b'))
    return page
def begin_money(page,kind,amt,note,cat=None):
    click(page,'money',t=kind)
    page.locator('#mNote').fill(note)
    page.locator('#mAmt').fill(amt)
    if cat: page.locator('#mCat').fill(cat)
    click(page,'moneyNext')

with sync_playwright() as pw:
    args=['--disable-dev-shm-usage']
    browser=pw.chromium.launch(executable_path=a.chromium, headless=True,args=args)
    try:
        # Isolated mobile-size Chromium, fallback localStorage, no network.
        mobile=browser.new_context(viewport={'width':393,'height':740},device_scale_factor=1,is_mobile=True,has_touch=True,color_scheme='dark',offline=True,accept_downloads=True)
        mob=get_page(mobile)
        expect(mob.locator('#sheet h2')).to_have_text('Neue Kasse')
        mob.locator('#sName').fill('SYNTHETISCH – Cortana Kasse QA')
        for n,c in {2000:2,1000:3,500:4,200:10,100:10,50:10}.items():
            mob.locator('[data-count="%s"]'%n).fill(str(c))
        click(mob,'cSave'); cash(mob,12500); log('01 setup: 125,00 €')
        tab(mob,'artikel')
        add_article(mob,'Marke','2,00',100,'2,00')
        add_article(mob,'Abendkasse','15,00')
        item={x['name']:x['id'] for x in state(mob)['articles']}
        mark,ticket=item['Marke'],item['Abendkasse']
        tab(mob,'kasse')
        click(mob,'addN',id=mark,n=10); click(mob,'addN',id=mark,n=10)
        click(mob,'add',id=ticket); click(mob,'add',id=ticket)
        expect(mob.locator('.ctotal b')).to_have_text('70,00 €')
        click(mob,'checkout'); pay_in(mob,{10000:1})
        expect(mob.locator('[data-act="payUn"][data-side="out"][data-d="2000"]')).to_have_text('1 × 20 €')
        expect(mob.locator('[data-act="payUn"][data-side="out"][data-d="1000"]')).to_have_text('1 × 10 €')
        click(mob,'payOk'); cash(mob,19500); log('02 sale: 195,00 €, 30 € change correct')
        click(mob,'mode',m='return'); click(mob,'redeemOpen')
        mob.locator('[data-redeem="%s"]'%mark).fill('12')
        click(mob,'rSave'); cash(mob,19500)
        assert totals(mob)['open']==8
        log('03 redeem 12: 8 outstanding')
        for _ in range(4): click(mob,'add',id=mark)
        click(mob,'checkout'); pay_out_manual(mob,{200:4}); click(mob,'payOk')
        cash(mob,18700); assert totals(mob)['open']==4
        log('04 refund 4: 187,00 €, 4 outstanding')
        tab(mob,'bericht')
        mid=out/'01-sicherung-nach-rueckgabe.json'; download(mob,'exportJson',mid)
        before=json.loads(mid.read_text()); assert before==state(mob)
        snapshot(mob,'01-mobile-report-mid')
        # New independent browser context, wide desktop viewport.
        desktop=browser.new_context(viewport={'width':1280,'height':800},offline=True,accept_downloads=True)
        pc=get_page(desktop)
        restore(pc,mid,False)
        expect(pc.locator('#sheet h2')).to_have_text('Neue Kasse')
        assert state(pc) is None
        restore(pc,mid); cash(pc,18700)
        assert state(pc)==before
        pc.reload(); expect(pc.locator('html')).to_have_class(re.compile(r'\bready\b')); cash(pc,18700)
        assert state(pc)==before; log('05 mobile -> desktop: download/import/cancel/reload matched full backup')
        tab(pc,'kasse'); click(pc,'mode',m='return')
        for _ in range(3): click(pc,'add',id=mark)
        click(pc,'tokenTip'); dialog(pc); cash(pc,18700)
        assert totals(pc)['tokenTips']==600 and totals(pc)['open']==1
        log('06 token tip: 6 €, 1 outstanding')
        tab(pc,'geld'); begin_money(pc,'expense','13,40','QA Getränke','Getränke')
        pay_out_manual(pc,{1000:1,200:2})
        expect(pc.locator('.status')).to_contain_text('0,60 € zu viel')
        click(pc,'payDiff'); dialog(pc); cash(pc,17300)
        log('07 expense: 14 € paid, discrepancy -0,60 €')
        begin_money(pc,'deposit','50','QA Einlage'); pay_in(pc,{5000:1}); click(pc,'payOk')
        cash(pc,22300)
        begin_money(pc,'withdrawal','20','QA Entnahme'); pay_out_manual(pc,{2000:1}); click(pc,'payOk')
        cash(pc,20300)
        click(pc,'exchange'); pay_in(pc,{1000:1}); pay_out_manual(pc,{500:2}); click(pc,'payOk')
        cash(pc,20300); log('08 deposit +50, withdrawal -20, exchange unchanged')
        tab(pc,'kasse'); click(pc,'mode',m='sale'); click(pc,'add',id=ticket); click(pc,'checkout')
        pay_in(pc,{1000:1,500:1,100:1}); click(pc,'payTip'); click(pc,'payOk')
        cash(pc,21900)
        tab(pc,'bericht'); click(pc,'costNew')
        pc.locator('#kCat').fill('Location'); pc.locator('#kNote').fill('QA Miete'); pc.locator('#kAmt').fill('40,00')
        click(pc,'costSave'); cash(pc,21900)
        tab(pc,'geld'); click(pc,'countOpen');
        pc.locator('[data-count="200"]').fill('3')
        click(pc,'cSave'); expect(pc.locator('#dialog')).to_contain_text('−2,00 €'); dialog(pc)
        cash(pc,21700); log('09 cash tip 1 €, noncash location 40 €, count discrepancy −2 €')
        # Independent cent totals and denominations.
        final=totals(pc); wanted={'cashTotal':21700,'sales':8500,'refunds':800,'revenue':7100,
          'costTotal':5340,'diffs':-260,'result':1500,'resultIfAllReturned':1300,
          'tips':700,'tipsCash':100,'tokenTips':600,'open':1,'openValue':200}
        for k,v in wanted.items(): assert final[k]==v,(k,final[k],v)
        assert final['arts'][str(mark)]['stock']==84
        cash_expected={10000:1,5000:1,1000:3,500:3,200:3,100:11,50:10}
        assert {int(k):v for k,v in final['cash'].items() if v}==cash_expected
        tab(pc,'bericht')
        expect(pc.locator('.result b')).to_have_text('+15,00 €')
        expect(pc.locator('.note.tip')).to_contain_text('7,00 €')
        expect(pc.locator('.note').first).to_contain_text('13,00 €')
        snapshot(pc,'02-desktop-report-final')
        finalpath=out/'02-sicherung-final.json'; csvpath=out/'02-abrechnung-final.csv'
        download(pc,'exportJson',finalpath); download(pc,'exportCsv',csvpath)
        actual_csv=list(csv.reader(io.StringIO(csvpath.read_text(encoding='utf-8-sig')),delimiter=';'))
        for row in [['Ergebnis','15,00'],['Kassenbestand laut App','217,00'],['Trinkgeld für Helfer (nicht im Ergebnis)','7,00'],['Marke','2,00','2,00','20','4','12','3','1','40,00','8,00','84']]:
            assert row in actual_csv,row
        log('10 report +15 €, cash 217 €, if refund all +13 €, stock 84; CSV verified')
        tab(mob,'bericht')
        # Existing synthetic mobile data must survive cancel and an unreadable backup.
        restore(mob,finalpath,False); cash(mob,18700)
        assert state(mob)==before
        bad=out/'malformed-synthetic.json'; bad.write_text('not JSON')
        with mob.expect_file_chooser() as f: click(mob,'importFile')
        f.value.set_files(str(bad))
        expect(mob.locator('#dialog h2')).to_have_text('Sicherung nicht geladen')
        dialog(mob); assert state(mob)==before
        log('10a cancel replacement and malformed backup preserve original populated event')
        restore(mob,finalpath); cash(mob,21700)
        assert state(mob)==state(pc) and totals(mob)==final
        mob.reload(); expect(mob.locator('html')).to_have_class(re.compile(r'\bready\b')); cash(mob,21700)
        assert totals(mob)==final
        tab(mob,'bericht'); snapshot(mob,'03-mobile-report-final')
        log('11 desktop -> mobile: full state and report matched after reload')
        # Correction and void only on the disposable desktop data after exporting baseline.
        tab(pc,'kasse'); click(pc,'mode',m='sale')
        click(pc,'add',id=mark);click(pc,'add',id=mark);click(pc,'checkout')
        pay_in(pc,{100:4});click(pc,'payOk');cash(pc,22100)
        txid=state(pc)['log'][-1]['id']; tab(pc,'verlauf');click(pc,'txOpen',id=txid);pc.locator('#sheet [data-act="txFix"]').click()
        pc.locator('[data-fix="0"]').fill('1'); click(pc,'fixNext')
        pay_out_manual(pc,{100:2});click(pc,'payOk');cash(pc,21900)
        click(pc,'txOpen',id=txid); expect(pc.locator('.hist')).to_contain_text('4,00 €')
        click(pc,'txVoid',id=txid);dialog(pc);cash(pc,21700)
        tx=state(pc)['log'][-1]; assert tx['voided'] and tx['history'][0]['flow']==400 and tx['flow']==200
        assert {k:totals(pc)[k] for k in wanted}==wanted
        log('12 correction and void: old booking preserved; all baseline totals restored')
        assert not errors, errors
        (out/'totals.json').write_text(json.dumps(final,ensure_ascii=False,indent=2))
        log('PASS: no page errors; no production data; offline shared UI only')
    finally:
        (out/'test.log').write_text('\n'.join(report)+'\nErrors: '+repr(errors)+'\n',encoding='utf-8')
        browser.close()
