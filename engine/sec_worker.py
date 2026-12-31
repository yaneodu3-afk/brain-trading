"""Runs inside its own Python with edgartools. One JSON request in, one JSON answer out. It never sees a book, a key or a member."""
import json
import os
import re
import sys


def facts(cik):
    from edgar.httprequests import download_json
    data = download_json(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json')
    rows = []
    for tag in ('NetIncomeLoss', 'NetIncomeLossAvailableToCommonStockholdersBasic', 'ProfitLoss', 'StockholdersEquity',
                'StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest', 'AssetsCurrent', 'LiabilitiesCurrent'):
        for unit, values in ((data['facts'].get('us-gaap') or {}).get(tag) or {}).get('units', {}).items():
            rows += [dict(tag=tag, unit=unit, **{k: r.get(k) for k in ('val', 'fy', 'fp', 'form', 'filed', 'start', 'end', 'accn')})
                     for r in values if r.get('form') in ('10-K', '10-Q')]
    return rows


def profiles(ciks):
    """Industry code of each filer. A company that cannot be read is left out, never guessed."""
    from edgar import Company
    out = {}
    for cik in ciks:
        try:
            c = Company(int(cik))
            if c.sic:
                out[str(cik)] = [str(c.sic), str(c.industry or '')]
        except Exception:
            continue
    return out


def insiders(cik, since):
    """Open-market purchases (P) and sales (S) only, from the original Form 4 documents."""
    from edgar import Company
    out, read = [], 0
    for filing in Company(int(cik)).get_filings(form='4', amendments=False):
        if str(filing.filing_date) < since:
            break
        read += 1
        if read > 120:
            raise ValueError('too many filings')
        form = filing.obj()
        table = form.market_trades
        if table is None:
            continue
        for row in table.to_dict('records'):
            if row.get('Code') in ('P', 'S'):
                out.append([str(row['Date'])[:10], row['Code'], float(row['Shares']), filing.accession_no])
    return dict(rows=out, filings=read)


if __name__ == '__main__':
    ask = json.loads(sys.stdin.read(200_000))
    # SEC wants to know who is asking. Without the person's own contact this names the app only, and SEC then refuses the filings themselves.
    os.environ['EDGAR_IDENTITY'] = ask.get('contact') or 'BrainTrading/2.1 local-research-app'
    os.environ['EDGAR_LOCAL_DATA_DIR'] = ask['folder']
    try:
        if ask['do'] == 'facts':
            answer = facts(ask['cik'])
        elif ask['do'] == 'profiles':
            answer = profiles(ask['ciks'][:200])
        elif ask['do'] == 'insiders' and ask.get('contact') and re.fullmatch(r'20\d\d-\d\d-\d\d', ask['since']):
            answer = insiders(ask['cik'], ask['since'])
        else:
            raise ValueError('request')
        out = dict(ok=True, data=answer)
    except Exception as exc:
        out = dict(ok=False, error=type(exc).__name__)
    sys.stdout.write('\n@@'+json.dumps(out, allow_nan=False))
