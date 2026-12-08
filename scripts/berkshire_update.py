#!/usr/bin/env python3
"""버크셔 포트폴리오 탭 데이터(docs/berkshire_data.js) 자동 갱신.

  python3 scripts/berkshire_update.py             SEC 공시 확인 → 새 분기면 입력 초안 생성 → 빌드
  python3 scripts/berkshire_update.py --offline   네트워크 없이 berkshire/inputs 만으로 빌드
  python3 scripts/berkshire_update.py --verify    (수동 실행용) 2026Q3 앵커 대조를 항상 수행

동작
  1. SEC EDGAR에서 버크셔(CIK 1067983)의 13F-HR(+/A)과 10-Q/10-K 목록을 읽는다.
  2. 두 공시가 모두 나온 가장 최근 분기가 berkshire/inputs 에 없으면(또는 13F 정정 공시가 추가되면)
     - 13F 정보표 전 행, 재무상태표 6개 계정을 SEC 원본(XML·XBRL)에서 자동으로 채우고
     - Level 3·지분법 장부가·영업부문(subs)은 직전 분기 값을 복사한 뒤 _pending_manual 에 표시한다.
     이때 파서가 맞는지 2026Q3 공시를 다시 읽어 핸드오프 팩 값과 대조(앵커)하고, 다르면 아무것도 쓰지 않는다.
  3. 가장 최근 분기 입력으로 7개 데이터셋을 만든다.
     - _pending_manual 이 비어 있으면 전체 검산 후 7개 모두 그 분기로 갱신(full)
     - 남아 있으면 보유종목·재무상태표만 새 분기, 대사·자산구성·부문은 직전 완성 분기 값 유지(partial)
  4. 내용이 바뀐 경우에만 docs/berkshire_data.js 를 쓴다.
     GITHUB_OUTPUT 이 있으면 pending/new_quarter 를 내보내 워크플로가 이슈를 열 수 있게 한다.

검산이 틀리면 파일을 쓰지 않고 종료 코드 1로 멈춘다. Python 3 표준 라이브러리만 사용.
"""
import datetime
import gzip
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BDIR = os.path.join(ROOT, 'berkshire')
INPUTS = os.path.join(BDIR, 'inputs')
OUT_JS = os.path.join(ROOT, 'docs', 'berkshire_data.js')
JS_PREFIX = 'window.BERKSHIRE_DATA = '

CIK = '1067983'
UA = os.environ.get('SEC_USER_AGENT') or 'SR Dashboard Portal (github.com/Supero8511/sr-dashboard-portal)'

# 파서 검증용 앵커: 핸드오프 팩(2026Q3)과 같은 값이 나와야 한다
ANCHOR_QUARTER = '2026Q3'
MANUAL_KEYS = ['level3_musd', 'equity_method_listed_carrying_musd', 'subs']
BAL_CONCEPTS = OrderedDict([
    ('equity_securities', 'EquitySecuritiesFvNi'),
    ('equity_method', 'EquityMethodInvestments'),
    ('cash', 'CashAndCashEquivalentsAtCarryingValue'),
    ('tbills', 'USTreasuryBills'),
    ('fixed_maturity', 'AvailableForSaleSecuritiesDebtSecurities'),
    ('total_assets', 'Assets'),
])
# 재무상태표가 '보험·기타' / '철도·유틸리티·에너지' 두 묶음으로 나뉘어 있어서 연결 합계가 없는 계정은 두 묶음을 더한다
GROUP_AXIS = 'ProductOrServiceAxis'
GROUP_MEMBERS = ('InsuranceAndOther', 'RailroadUtilitiesAndEnergy')


class Fail(Exception):
    pass


def die(msg):
    raise Fail(msg)


def pct(part, whole, digits=1):
    return round(part / whole * 100, digits)


def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f, object_pairs_hook=OrderedDict)


def dump_json(obj, path):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write('\n')


def quarter_of(period):
    """'2026-09-30' -> '2026Q3'"""
    y, m = int(period[:4]), int(period[5:7])
    return f'{y}Q{(m - 1) // 3 + 1}'


def prev_quarter(q):
    y, n = int(q[:4]), int(q[5])
    return f'{y - 1}Q4' if n == 1 else f'{y}Q{n - 1}'


def input_quarters():
    return sorted(f[:-5] for f in os.listdir(INPUTS) if re.fullmatch(r'\d{4}Q[1-4]\.json', f))


# ---------------------------------------------------------------- SEC 읽기

def sec_get(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Encoding': 'gzip'})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    data = gzip.decompress(data)
            time.sleep(0.25)  # SEC 공정 사용 한도(초당 10건) 안쪽
            return data
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    die(f'SEC 요청 실패 {url}: {last}')


def list_filings():
    sub = json.loads(sec_get(f'https://data.sec.gov/submissions/CIK{int(CIK):010d}.json'))
    r = sub['filings']['recent']
    out = []
    for i, form in enumerate(r['form']):
        if form in ('13F-HR', '13F-HR/A', '10-Q', '10-K', '10-K/A', '10-Q/A'):
            out.append(dict(form=form, accn=r['accessionNumber'][i], filed=r['filingDate'][i],
                            period=r['reportDate'][i]))
    return out


def filing_files(accn):
    idx = json.loads(sec_get(f'https://www.sec.gov/Archives/edgar/data/{CIK}/{accn.replace("-", "")}/index.json'))
    return [it['name'] for it in idx['directory']['item']]


def filing_url(accn, name):
    return f'https://www.sec.gov/Archives/edgar/data/{CIK}/{accn.replace("-", "")}/{name}'


def local(tag):
    return tag.rsplit('}', 1)[-1].rsplit(':', 1)[-1]


def child_text(el, name):
    for c in el.iter():
        if local(c.tag) == name:
            return (c.text or '').strip()
    return ''


def parse_13f(accn):
    """13F 한 건 → (행 목록, 표지 행 수, 표지 총액, 정정 유형)"""
    names = filing_files(accn)
    infos = [n for n in names if n.lower().endswith('.xml') and n.lower() != 'primary_doc.xml']
    if 'primary_doc.xml' not in names or len(infos) != 1:
        die(f'13F {accn}: 표지/정보표 XML을 찾지 못함 ({names})')
    cover = ET.fromstring(sec_get(filing_url(accn, 'primary_doc.xml')))
    cover_rows = int(child_text(cover, 'tableEntryTotal') or 0)
    cover_total = int(child_text(cover, 'tableValueTotal') or 0)
    amend = child_text(cover, 'amendmentType').upper()
    table = ET.fromstring(sec_get(filing_url(accn, infos[0])))
    rows = []
    for it in table.iter():
        if local(it.tag) != 'infoTable':
            continue
        f = {local(c.tag): (c.text or '').strip() for c in it.iter()}
        rows.append(' | '.join([f.get('nameOfIssuer', ''), f.get('titleOfClass', ''), f.get('cusip', ''),
                                str(int(f.get('value', '0'))), str(int(f.get('sshPrnamt', '0'))),
                                f.get('otherManager', '')]))
    if len(rows) != cover_rows:
        die(f'13F {accn}: 정보표 {len(rows)}행 ≠ 표지 {cover_rows}행')
    if sum(int(r.split(' | ')[3]) for r in rows) != cover_total:
        die(f'13F {accn}: 정보표 합계 ≠ 표지 총액 {cover_total:,}')
    return rows, cover_rows, cover_total, amend


def fetch_13f(period, filings):
    """분기 13F(원본+정정) → 합친 행, 표지 합계, 공시 목록"""
    fs = sorted([f for f in filings if f['form'] in ('13F-HR', '13F-HR/A') and f['period'] == period],
                key=lambda f: (f['filed'], f['accn']))
    if not fs or fs[0]['form'] != '13F-HR':
        die(f'{period} 13F-HR 원본이 없음')
    rows, n_rows, total, used = [], 0, 0, []
    for f in fs:
        r, n, t, amend = parse_13f(f['accn'])
        if f['form'] == '13F-HR' or 'RESTATEMENT' in amend:
            rows, n_rows, total, used = list(r), n, t, []
        else:  # NEW HOLDINGS: 기존 행에 추가
            rows += r
            n_rows += n
            total += t
        used.append(OrderedDict(accn=f['accn'], form=f['form'], filed=f['filed']))
    return rows, n_rows, total, used


def fetch_balance(accn, period):
    """10-Q/10-K XBRL 인스턴스 → 재무상태표 6개 계정(백만 달러)"""
    names = filing_files(accn)
    inst = [n for n in names if n.endswith('_htm.xml')] or \
           [n for n in names if re.fullmatch(r'[a-z]+-\d{8}\.xml', n)]
    if len(inst) != 1:
        die(f'{accn}: XBRL 인스턴스 파일을 하나로 특정하지 못함 ({inst})')
    root = ET.fromstring(sec_get(filing_url(accn, inst[0])))
    ctx = {}
    for c in root:
        if local(c.tag) != 'context':
            continue
        instant = child_text(c, 'instant')
        dims = {}
        for m in c.iter():
            if local(m.tag) in ('explicitMember', 'typedMember'):
                dims[local(m.get('dimension', ''))] = local((m.text or '').strip()) if m.text else 'typed'
        ctx[c.get('id')] = (instant, dims)
    want = {v: k for k, v in BAL_CONCEPTS.items()}
    plain, grouped = {}, {}
    for el in root:
        name = local(el.tag)
        if name not in want or el.get('contextRef') not in ctx:
            continue
        instant, dims = ctx[el.get('contextRef')]
        if instant != period or not (el.text or '').strip():
            continue
        v = float(el.text.strip())
        key = want[name]
        if not dims:
            plain[key] = v
        elif list(dims) == [GROUP_AXIS] and dims[GROUP_AXIS].startswith(GROUP_MEMBERS):
            grouped.setdefault(key, {})[dims[GROUP_AXIS]] = v  # 같은 묶음 중복 표기는 하나로
    out = OrderedDict()
    for key, concept in BAL_CONCEPTS.items():
        if key in plain:
            v = plain[key]
        elif key in grouped:
            v = sum(grouped[key].values())
        else:
            die(f'{accn}: {concept} ({period}) 값을 찾지 못함')
        out[key] = int(round(v / 1e6))
    return out


# ---------------------------------------------------------------- 새 분기 초안

def make_meta(q):
    """분기 정보로 자동 데이터셋의 출처 문구를 만든다 (japan, japan_res, subs 는 입력 파일 값을 쓴다)"""
    y, n = q['quarter'][:4], q['quarter'][5]
    tq = q['tenq']
    doc = f'Form 10-K {y}' if tq['form'].startswith('10-K') else f'Form 10-Q {y}년 {n}분기'
    f13 = q['f13']
    amends = [f for f in f13.get('filings', []) if f['form'] == '13F-HR/A']
    first = (f13.get('filings') or [{'filed': ''}])[0]['filed']
    amend_txt = f', 정정 {len(amends)}건 반영' if amends else ''
    m = q.setdefault('meta', OrderedDict())
    m['asset_split'] = [
        OrderedDict(label='원자료', value=f'{doc} 재무상태표·주석, Form 13F-HR ({q["as_of"]} 기준)'),
        OrderedDict(label='가공', value=f'총자산 {q["balance_musd"]["total_assets"]:,}백만 달러를 상장·비상장·현금성으로 재분류. '
                                       '13F 밖 상장주와 자회사 사업자산은 계산치. 상장은 시가, 비상장 자회사는 부채 차감 전 장부상 자산')]
    m['balance'] = [OrderedDict(label='원자료', value=f'{doc} 연결재무상태표 ({q["as_of"]})')]
    m['holdings'] = [
        OrderedDict(label='원자료', value=f'Form 13F-HR ({q["as_of"]} 기준, {first} 제출{amend_txt}), 정보표 {f13["cover_rows"]}행'),
        OrderedDict(label='가공', value='발행사별로 행을 합산. 산업군과 세부 업종은 각 사 사업 내용을 보고 직접 분류. '
                                       f'비중 = 평가액 ÷ 13F 총액 {f13["cover_total_usd"]:,}달러')]
    m['bridge'] = [OrderedDict(label='원자료', value=f'Form 13F-HR 표지, {doc} 투자 주석·지분법 주석·공정가치 주석')]
    return q


def make_draft(qname, period, prev, rows, n_rows, total, f13_used, tenq, balance):
    q = json.loads(json.dumps(prev), object_pairs_hook=OrderedDict)
    q['quarter'], q['as_of'] = qname, period
    rows_file = f'13f_rows_{qname}.txt'
    with open(os.path.join(INPUTS, rows_file), 'w', encoding='utf-8') as f:
        f.write('\n'.join(rows) + '\n')
    q['f13'].update(rows_file=rows_file, cover_rows=n_rows, cover_total_usd=total, filings=f13_used)
    q['tenq'] = tenq
    q['balance_musd'] = balance
    issuers = list(OrderedDict.fromkeys(r.split(' | ')[0] for r in rows))
    imap = q['issuer_map']
    for k in [k for k in imap if k not in issuers]:
        print('알림: 이번 13F에 없는 발행사(매도 추정) → issuer_map에서 제외:', k)
        del imap[k]
    unclassified = [k for k, v in imap.items() if v.get('slug') == 'etc']
    for k in issuers:
        if k not in imap:
            title = k.title()
            imap[k] = OrderedDict(company=title, short=title, industry='미분류', slug='etc', sub_industry='')
            unclassified.append(k)
    q['f13']['equity_method_issuers'] = [k for k in q['f13']['equity_method_issuers'] if k in issuers]
    q['_pending_manual'] = list(MANUAL_KEYS)
    q['_unclassified'] = unclassified
    q.setdefault('checks', OrderedDict())
    for k in ('subs_revenue_musd', 'subs_pretax_musd'):
        q['checks'].pop(k, None)
    form = tenq['form']
    bl = q['bridge_labels']
    bl['eq_method']['basis'] = f'13F, {form} 지분법 주석'
    bl['oxy_pref']['basis'] = f'{form} 공정가치 주석 (Level 3)'
    bl['oxy_warrant']['basis'] = f'{form} 공정가치 주석 (Level 3)'
    bl['eq_total']['item'] = f'{form} 지분증권 합계'
    bl['eq_total']['basis'] = f'{form} 투자 주석'
    y, n = qname[:4], int(qname[5])
    span = '1~12월 연간' if tenq['form'].startswith('10-K') else f'1~{n * 3}월 누적'
    doc = f'Form 10-K {y}' if tenq['form'].startswith('10-K') else f'Form 10-Q {y}년 {n}분기'
    q['meta']['subs'] = [OrderedDict(label='원자료', value=f'{doc} 영업부문 주석·MD&A ({y}년 {span})'),
                         OrderedDict(label='가공', value='이익 비중 = 부문 세전이익 ÷ 영업부문 합계')]
    return make_meta(q)


def verify_parsers(filings):
    """2026Q3 공시를 다시 읽어 저장된 핸드오프 팩 값과 같은지 확인 (태그·파서 변경 감지)"""
    a = load_json(os.path.join(INPUTS, ANCHOR_QUARTER + '.json'))
    rows, n_rows, total, _ = fetch_13f(a['as_of'], filings)
    with open(os.path.join(INPUTS, a['f13']['rows_file']), encoding='utf-8') as f:
        saved = [l.strip() for l in f if l.strip()]
    if sorted(rows) != sorted(saved) or n_rows != a['f13']['cover_rows'] or total != a['f13']['cover_total_usd']:
        die('앵커 불일치: 2026Q3 13F를 다시 읽은 결과가 저장된 정보표와 다름 (SEC 형식 변경 의심)')
    bal = fetch_balance(a['tenq']['accn'], a['as_of'])
    if dict(bal) != dict(a['balance_musd']):
        die(f'앵커 불일치: 2026Q3 재무상태표 재계산 {dict(bal)} ≠ 저장값 {dict(a["balance_musd"])} (XBRL 태그 변경 의심)')
    print('앵커 통과: 2026Q3 13F·재무상태표 재계산값 일치')


def sync_with_sec():
    """새 분기·정정 공시를 찾아 입력 초안을 만든다. 만든 분기 이름(없으면 None)을 돌려준다."""
    filings = list_filings()
    tenqs = {f['period']: f for f in sorted(filings, key=lambda f: f['filed'])
             if f['form'] in ('10-Q', '10-K', '10-Q/A', '10-K/A')}
    periods = sorted({f['period'] for f in filings if f['form'] == '13F-HR'} & set(tenqs))
    if not periods:
        print('13F와 10-Q/10-K가 모두 나온 분기가 없음')
        return None
    period = periods[-1]
    qname = quarter_of(period)
    have = input_quarters()
    path = os.path.join(INPUTS, qname + '.json')
    f13_accns = [f['accn'] for f in filings if f['form'] in ('13F-HR', '13F-HR/A') and f['period'] == period]
    if qname in have:
        cur = load_json(path)
        if sorted(f['accn'] for f in cur['f13'].get('filings', [])) == sorted(f13_accns):
            print(f'최신 분기 {qname}: 이미 반영됨')
            return None
        print(f'{qname}: 13F 정정 공시 추가 감지 → 정보표 다시 읽음')
    elif have and qname < have[-1]:
        return None
    verify_parsers(filings)
    rows, n_rows, total, used = fetch_13f(period, filings)
    t = tenqs[period]
    tenq = OrderedDict(form=t['form'].replace('/A', ''), accn=t['accn'], filed=t['filed'])
    if qname in have:  # 정정 공시만 반영, 수동 입력값은 그대로
        q = load_json(path)
        with open(os.path.join(INPUTS, q['f13']['rows_file']), 'w', encoding='utf-8') as f:
            f.write('\n'.join(rows) + '\n')
        q['f13'].update(cover_rows=n_rows, cover_total_usd=total, filings=used)
        issuers = OrderedDict.fromkeys(r.split(' | ')[0] for r in rows)
        for k in issuers:
            if k not in q['issuer_map']:
                title = k.title()
                q['issuer_map'][k] = OrderedDict(company=title, short=title, industry='미분류', slug='etc', sub_industry='')
                q['_unclassified'] = q.get('_unclassified', []) + [k]
        dump_json(make_meta(q), path)
        return qname
    prev_name = [h for h in have if h < qname][-1]
    balance = fetch_balance(t['accn'], period)
    q = make_draft(qname, period, load_json(os.path.join(INPUTS, prev_name + '.json')),
                   rows, n_rows, total, used, tenq, balance)
    dump_json(q, path)
    print(f'새 분기 {qname} 입력 초안 생성 (13F {n_rows}행, 총자산 {balance["total_assets"]:,}백만 달러)')
    return qname


# ---------------------------------------------------------------- 빌드

def read_rows(q):
    with open(os.path.join(INPUTS, q['f13']['rows_file']), encoding='utf-8') as f:
        rows = [l.strip().split(' | ') for l in f if l.strip()]
    if len(rows) != q['f13']['cover_rows']:
        die(f"{q['quarter']} 13F 행 수 {len(rows)} ≠ 표지 {q['f13']['cover_rows']}")
    total = sum(int(r[3]) for r in rows)
    if total != q['f13']['cover_total_usd']:
        die(f"{q['quarter']} 13F 합계 {total:,} ≠ 표지 {q['f13']['cover_total_usd']:,}")
    return rows, total


def build_holdings(q, rows, total_usd):
    agg = OrderedDict()
    for r in rows:
        v, s = agg.get(r[0], (0, 0))
        agg[r[0]] = (v + int(r[3]), s + int(r[4]))
    imap = q['issuer_map']
    missing = [k for k in agg if k not in imap]
    if missing:
        die('issuer_map에 없는 발행사: ' + ', '.join(missing))
    out = []
    for k, m in imap.items():
        if k not in agg:
            continue
        v, s = agg[k]
        out.append(OrderedDict(company=m['company'], short=m['short'], industry=m['industry'], slug=m['slug'],
                               sub_industry=m['sub_industry'], shares=s,
                               value_musd=round(v / 1e6) if v >= 1e6 else round(v / 1e6, 1),
                               weight_pct=pct(v, total_usd, 2), value_usd=v))
    return out, agg


def build_balance(q):
    b = q['balance_musd']
    subs_assets = b['total_assets'] - (b['equity_securities'] + b['equity_method'] + b['cash'] + b['tbills'] + b['fixed_maturity'])
    if subs_assets <= 0:
        die(f'자회사 사업자산 계산치가 0 이하({subs_assets:,}). 재무상태표 입력 확인')
    vals = dict(b, subsidiary_assets=subs_assets)
    return [OrderedDict(item=label, amount_musd=vals[k], pct_of_assets=pct(vals[k], b['total_assets']),
                        is_total=(k == 'total_assets')) for k, label in q['balance_labels'].items()], subs_assets


def build_bridge_split(q, agg, total_usd, subs_assets):
    b, l3 = q['balance_musd'], q['level3_musd']
    f13 = q['f13']
    f13_total = round(total_usd / 1e6)
    eqm_13f = round(sum(agg[k][0] for k in f13['equity_method_issuers'] if k in agg) / 1e6)
    other_l3 = l3['total'] - l3['oxy_preferred'] - l3['oxy_warrants']
    if other_l3 < 0:
        die('Level 3 합계가 옥시덴탈 우선주+워런트보다 작음')
    residual = b['equity_securities'] - (f13_total - eqm_13f + l3['total'])
    if residual < 0:
        die(f'13F 밖 잔여가 음수({residual:,}). 지분증권·Level 3 입력을 확인')
    amounts = OrderedDict(f13_total=f13_total, eq_method=-eqm_13f, oxy_pref=l3['oxy_preferred'],
                          oxy_warrant=l3['oxy_warrants'], other_l3=other_l3, residual=residual,
                          eq_total=b['equity_securities'])
    labels = q['bridge_labels']
    bridge = [OrderedDict(item=labels[k]['item'], amount_musd=a,
                          basis=labels[k]['basis'].replace('{l3_total}', f"{l3['total']:,}"),
                          is_total=(k == 'eq_total'), key=k) for k, a in amounts.items()]
    eqm_carry = sum(q['equity_method_listed_carrying_musd'].values())
    split = [
        ('상장 지분', 'listed', '13F 종목', f13_total - eqm_13f),
        ('상장 지분', 'listed', '13F 밖 상장주', residual),
        ('상장 지분', 'listed', '지분법 상장주(장부가)', eqm_carry),
        ('비상장', 'unlisted', '자회사 사업자산', subs_assets),
        ('비상장', 'unlisted', '비상장 증권', l3['total'] + b['equity_method'] - eqm_carry),
        ('현금·국채·채권', 'cash', '미국 단기국채', b['tbills']),
        ('현금·국채·채권', 'cash', '현금·현금성자산', b['cash']),
        ('현금·국채·채권', 'cash', '채권', b['fixed_maturity']),
    ]
    if sum(s[3] for s in split) != b['total_assets']:
        die('자산 구성 8개 항목 합 ≠ 총자산')
    asset_split = [OrderedDict(item=i, group=g, slug=s, value_musd=v, pct=pct(v, b['total_assets'])) for g, s, i, v in split]
    return bridge, asset_split


def build_subs(q):
    chk = q.get('checks', {})
    rev = sum(r['revenue_musd'] for r in q['subs'])
    pre = sum(r['pretax_musd'] for r in q['subs'])
    for name, got in (('subs_revenue_musd', rev), ('subs_pretax_musd', pre)):
        if name not in chk:
            die(f'{q["quarter"]} checks.{name}(10-Q 합계)가 없음')
        if chk[name] != got:
            die(f'부문 합계 {name} {got:,} ≠ 10-Q 합계 {chk[name]:,}')
    rows = [OrderedDict(segment=r['segment'], industry=r['industry'], companies=r['companies'],
                        revenue_musd=r['revenue_musd'], pretax_musd=r['pretax_musd'],
                        share_pct=pct(r['pretax_musd'], pre), is_total=False) for r in q['subs']]
    rows.append(OrderedDict(segment='합계', industry='', companies='', revenue_musd=rev, pretax_musd=pre,
                            share_pct=100.0, is_total=True))
    return rows


def build_japan(q):
    chk = q.get('checks', {})
    japan = [OrderedDict(r, is_total=False) for r in q['japan']]
    jt = {k: sum(r[k] for r in q['japan']) for k in ('cost_musd', 'market_musd', 'dividend_musd')}
    for k, v in jt.items():
        if 'japan_' + k in chk and chk['japan_' + k] != v:
            die(f"일본 5개사 {k} 합 {v:,} ≠ 주주서한 합계 {chk['japan_' + k]:,}")
    japan.append(OrderedDict(company='합계', ownership_pct=None, cost_musd=jt['cost_musd'],
                             market_musd=jt['market_musd'], dividend_musd=jt['dividend_musd'], is_total=True))
    mm = round(sum(r['mm_profit_bnyen'] for r in q['japan_res']), 1)
    net = round(sum(r['net_profit_bnyen'] for r in q['japan_res']), 1)
    res = [OrderedDict(company=r['company'], mm_profit_bnyen=r['mm_profit_bnyen'], net_profit_bnyen=r['net_profit_bnyen'],
                       share_pct=pct(r['mm_profit_bnyen'], r['net_profit_bnyen']), interests=r['interests'],
                       is_total=False) for r in q['japan_res']]
    res.append(OrderedDict(company='합계', mm_profit_bnyen=mm, net_profit_bnyen=net, share_pct=pct(mm, net),
                           interests='', is_total=True))
    return japan, res


def build_quarter(qname):
    """분기 하나의 7개 데이터셋. 수동 입력이 남은 분기는 대사·자산구성·부문을 직전 완성 분기에서 가져온다."""
    q = make_meta(load_json(os.path.join(INPUTS, qname + '.json')))
    rows, total_usd = read_rows(q)
    holdings, agg = build_holdings(q, rows, total_usd)
    balance, subs_assets = build_balance(q)
    japan, japan_res = build_japan(q)
    pending = list(q.get('_pending_manual') or [])
    sets = OrderedDict()
    stale = OrderedDict()
    if not pending:
        bridge, asset_split = build_bridge_split(q, agg, total_usd, subs_assets)
        subs = build_subs(q)
        src = None
    else:
        older = [h for h in input_quarters() if h < qname]
        if not older:
            die(f'{qname} 수동 입력 대기 중인데 이전 분기 입력이 없음')
        src = build_quarter(older[-1])
        for k in ('asset_split', 'bridge', 'subs'):
            stale[k] = src['status']['stale'].get(k, src['status']['quarter'])
    for name, rows_ in (('asset_split', None if pending else asset_split), ('balance', balance),
                        ('holdings', holdings), ('bridge', None if pending else bridge),
                        ('japan', japan), ('japan_res', japan_res), ('subs', None if pending else subs)):
        if rows_ is None:
            sets[name] = src[name]
        else:
            sets[name] = OrderedDict(rows=rows_, meta=q['meta'][name])
    f13 = q['f13']
    status = OrderedDict(
        quarter=qname, as_of=q['as_of'],
        f13_filed=(f13.get('filings') or [{'filed': ''}])[0]['filed'],
        f13_rows=f13['cover_rows'], f13_total_usd=f13['cover_total_usd'],
        tenq_form=q['tenq']['form'], tenq_filed=q['tenq']['filed'],
        mode='partial' if pending else 'full', pending=pending,
        unclassified=list(q.get('_unclassified') or []), stale=stale)
    out = OrderedDict(status=status)
    out.update(sets)
    return out


def write_js(data):
    """내용이 바뀐 경우에만 쓴다. 바뀌었으면 True"""
    old = None
    if os.path.exists(OUT_JS):
        txt = open(OUT_JS, encoding='utf-8').read().strip()
        if JS_PREFIX in txt:
            try:
                old = json.loads(txt[txt.index(JS_PREFIX) + len(JS_PREFIX):].rstrip(';'), object_pairs_hook=OrderedDict)
                old['status'].pop('built', None)
            except Exception:  # noqa: BLE001
                old = None
    if old == json.loads(json.dumps(data), object_pairs_hook=OrderedDict):
        return False
    data = json.loads(json.dumps(data), object_pairs_hook=OrderedDict)
    data['status']['built'] = datetime.date.today().isoformat()
    os.makedirs(os.path.dirname(OUT_JS), exist_ok=True)
    with open(OUT_JS, 'w', encoding='utf-8') as f:
        f.write('/* 자동 생성: scripts/berkshire_update.py — 직접 고치지 말고 berkshire/inputs 를 고칠 것 */\n')
        f.write(JS_PREFIX + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + ';\n')
    return True


def gh_output(**kv):
    path = os.environ.get('GITHUB_OUTPUT')
    if not path:
        return
    with open(path, 'a', encoding='utf-8') as f:
        for k, v in kv.items():
            f.write(f'{k}={v}\n')


def main(argv):
    offline = '--offline' in argv
    new_q = None
    if not offline:
        if '--verify' in argv:  # 수동 실행 시: SEC 접근과 파서를 2026Q3 앵커로 매번 점검
            verify_parsers(list_filings())
        new_q = sync_with_sec()
    latest = input_quarters()[-1]
    data = build_quarter(latest)
    changed = write_js(data)
    st = data['status']
    print(f"빌드 {latest} ({st['mode']}) · 13F {st['f13_rows']}행 · 수동 대기 {st['pending'] or '없음'} · "
          f"미분류 {len(st['unclassified'])} · berkshire_data.js {'갱신' if changed else '변경 없음'}")
    gh_output(quarter=latest, mode=st['mode'], new_quarter=new_q or '',
              pending=','.join(st['pending']), unclassified=','.join(st['unclassified']),
              changed='true' if changed else 'false')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Fail as e:
        sys.exit('검산 실패: ' + str(e))
