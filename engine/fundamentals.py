"""Normalise publicly filed duration facts and balances before calculating ratios."""
from collections import defaultdict
from datetime import date,timedelta
from statistics import median
from .rules import number
from .sources import Unavailable

KR={
    'OperatingIncomeLoss':'operating','CashAndCashEquivalents':'cash',
    'CurrentLoansReceived':'shortDebt','ShorttermBorrowings':'shortDebt',
    'CurrentPortionOfLongtermBorrowings':'currentDebt','NoncurrentPortionOfNoncurrentLoansReceived':'longDebt',
    'NoncurrentPortionOfNoncurrentBondsIssued':'bonds','EquityAttributableToOwnersOfParent':'owners',
    'AdjustmentsForDepreciationExpense':'depreciation','AdjustmentsForAmortisationExpense':'amortization',
    'Revenue':'sales','ProfitLoss':'profit','DilutedEarningsLossPerShare':'eps',
    'CurrentAssets':'assets','CurrentLiabilities':'liabilities','Equity':'equity',
    'CurrentTradeReceivables':'receivables','Inventories':'inventory',
    'CashFlowsFromUsedInOperatingActivities':'cfo',
    'CashFlowsFromUsedInInvestingActivities':'cfi',
    'CashFlowsFromUsedInFinancingActivities':'cff',
    'PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities':'ppe',
    'PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities':'intangible'
}
US={
    'IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest':'beforeTax',
    'NonoperatingIncomeExpense':'nonOperatingIncome','DebtCurrent':'debtCurrentTotal',
    'OperatingIncomeLoss':'operating','DepreciationDepletionAndAmortization':'da',
    'CashAndCashEquivalentsAtCarryingValue':'cash','CommonStockSharesOutstanding':'outstanding',
    'WeightedAverageNumberOfDilutedSharesOutstanding':'diluted','CommercialPaper':'shortDebt',
    'LongTermDebtCurrent':'currentDebt','LongTermDebtNoncurrent':'longDebt','LongTermDebt':'totalDebt',
    'RevenueFromContractWithCustomerExcludingAssessedTax':'sales','Revenues':'sales',
    'SalesRevenueNet':'sales','NetIncomeLoss':'profit','EarningsPerShareDiluted':'eps',
    'AssetsCurrent':'assets','LiabilitiesCurrent':'liabilities','StockholdersEquity':'equity',
    'InventoryNet':'inventory','AccountsReceivableNetCurrent':'receivables',
    'NetCashProvidedByUsedInOperatingActivities':'cfo',
    'NetCashProvidedByUsedInInvestingActivities':'cfi',
    'NetCashProvidedByUsedInFinancingActivities':'cff',
    'PaymentsToAcquirePropertyPlantAndEquipment':'ppe',
    'PaymentsToAcquireIntangibleAssets':'intangible',
}
BALANCES={'assets','liabilities','equity','receivables','inventory','owners','cash','outstanding',
          'shortDebt','debtCurrentTotal','currentDebt','longDebt','totalDebt','bonds'}
FLOWS={'cfo','cfi','cff','ppe','intangible','depreciation','amortization'}
QUARTER={'11013':1,'11012':2,'11014':3,'11011':4}


def iso(d):
    return date.fromisoformat(str(d)[:10])


def growth(a,b):
    return round(100*(a-b)/abs(b),4)


def korean(rows,day):
    books=defaultdict(dict)
    for r in rows:
        q=QUARTER.get(r.get('reprt_code'))
        key=KR.get((r.get('account_id') or '').split('_')[-1])
        if not q or not key or r.get('currency')!='KRW':
            continue
        section=r['sj_div']
        permitted=('BS',) if key in BALANCES else (('CF',) if key in FLOWS else ('IS','CIS'))
        if section not in permitted:
            continue
        when=iso(r['rcept_no'][:8])
        if when>day:
            continue
        y=int(r['bsns_year'])
        row=books[(r['fs_div'],y,q,r['rcept_no'])]
        row.update(year=y,quarter=q,receipt=r['rcept_no'],filed=when.isoformat(),scope=r['fs_div'],
                   name=r.get('corp_name'),corp=r.get('corp_code'),days=(date(y+q//4,3*q%12+1,1)-date(y,1,1)).days)
        # Domestic interim IS amounts use cumulative figures. CF is already cumulative.
        cumulative=q in (2,3) and section in ('IS','CIS')
        value=r.get('thstrm_add_amount' if cumulative else 'thstrm_amount')
        if value not in (None,'','-') and (section!='CIS' or key not in row):
            row[key]=number(str(value).replace(',',''))
    if not books:
        raise Unavailable('원화 재무제표 미확인')
    latest=max(books,key=lambda k:(k[1],k[2],k[0]=='CFS',k[3]))
    return {(y,q):books[k] for k in sorted(books) for fs,y,q,rcpt in [k] if fs==latest[0]}


def american(rows,day):
    # Use only the issuer's current period in each filing, never a comparative column
    # accidentally labelled with the year in which it was filed.
    grouped=defaultdict(list)
    for r in rows:
        key=US.get(r['tag'])
        # The Lilly cash-flow line in these specific filings reports all PP&E purchases
        # under the 'Other' tag. Do not generalize it to other issuers or filings.
        if (r['tag']=='PaymentsToAcquireOtherPropertyPlantAndEquipment'
            and str(r.get('cik')).lstrip('0')=='59478'
            and r.get('accn') in {'0000059478-26-000108','0000059478-25-000254','0000059478-26-000013'}):
            key='otherPPE'
        if (not key or r['namespace']!='us-gaap' or r['form'] not in ('10-K','10-Q')
            or r['unit']!=('USD/shares' if key=='eps' else 'shares' if key in ('outstanding','diluted') else 'USD')
            or not r['end'] or not r['fy']
            or iso(r['filed'])>day or iso(r['end'])>iso(r['filed'])):
            continue
        q={'Q1':1,'Q2':2,'Q3':3,'FY':4}.get(r['fp'])
        if q:
            grouped[(int(r['fy']),q,iso(r['filed']),r['accn'])].append((key,r))
    periods={}
    for (y,q,filed,accn),facts in sorted(grouped.items()):
        end=max(iso(r['end']) for _,r in facts)
        row=dict(year=y,quarter=q,filed=filed.isoformat(),receipt=accn,scope='US GAAP',end=end.isoformat())
        for key,r in facts:
            if iso(r['end'])!=end:
                continue
            if key not in BALANCES:
                if not r.get('start'):
                    continue
                days=(end-iso(r['start'])).days+1
                if abs(days-q*91)>15:
                    continue
                row['days']=days
            if key not in row or r['tag']=='RevenueFromContractWithCustomerExcludingAssessedTax':
                row[key]=number(r['val'])
        if 'days' in row:
            if 'otherPPE' in row:
                row.setdefault('ppe',row.pop('otherPPE'))
            periods[y,q]=row
    if not periods:
        raise Unavailable('미국 달러 기준 10-K·10-Q 미확인')
    return periods


def trailing(periods,y,q,key):
    val=periods[y,q][key]
    return val if q==4 else val+periods[y-1,4][key]-periods[y-1,q][key]


def measurements(periods,market):
    y,q=max(periods)
    cur=periods[y,q]
    prior=periods.get((y-1,q),{})
    start=periods.get((y-1,4),{})
    result={k:cur[k] for k in ('assets','liabilities','cfo','cfi','cff') if k in cur}
    if 'ppe' in cur:
        result['capex']=abs(cur['ppe'])+abs(cur.get('intangible',0))
    for key in ('sales','profit'):
        if key in cur and prior.get(key):
            result[key+'Growth']=growth(cur[key],prior[key])
    if 'equity' in cur and 'equity' in prior and min(cur['equity'],prior['equity'])>0:
        try:
            result['roe']=round(200*trailing(periods,y,q,'profit')/(cur['equity']+prior['equity']),4)
        except KeyError:
            pass
    if market=='KR':
        if 'sales' in cur:
            result.update(sales=cur['sales'],days=cur['days'])
        if 'receivables' in cur and 'receivables' in start:
            result['ar']=(cur['receivables']+start['receivables'])/2
        if {'assets','liabilities','cfo'}<=result.keys() and result['liabilities']>0:
            ratio=result['assets']/result['liabilities']
            result['finance']='위험' if ratio<1 and result['cfo']<0 else (
                '주의' if ratio<1 or result['cfo']<=0 else '양호')
    return result


def forecast(periods,year):
    """Explicit local estimate built from reported diluted EPS, never analyst consensus."""
    y,q=max(periods)
    if not year-1<=y<=year+int(q<4):
        raise Unavailable('최근 결산 EPS 미확인')
    try:
        ttm=trailing(periods,y,q,'eps')
    except KeyError:
        raise Unavailable('최근 12개월 희석 EPS 미확인') from None
    if ttm<=0:
        raise Unavailable('적자 종목은 자동 PER 산정 보류')
    eps=[periods.get((yr,4),{}).get('eps') for yr in range(y-5,y+int(q==4))]
    changes=[growth(b,a) for a,b in zip(eps,eps[1:]) if a and b and a>0 and b>0]
    if len(changes)<2:
        raise Unavailable('양수 EPS 이력 부족')
    rate=max(-15,min(15,median(changes)))
    # Project from trailing EPS at fiscal period end to each annual horizon.
    forward=[round(ttm*(1+rate/100)**(year+i-y+(4-q)/4),4) for i in (1,2,3)]
    if min(forward)<=0:
        raise Unavailable('EPS 추정 범위 밖')
    return dict(method='PER',forward=forward,growth=rate)


def summary(periods,market):
    y,q=max(periods)
    cur=periods[y,q]
    unit=100_000_000 if market=='KR' else 1_000_000
    label='억원' if market=='KR' else '백만 달러'
    quarter={1:'1분기',2:'반기',3:'3분기',4:'연간'}[q]
    info=[f"{y}년 {quarter} 누적 · {cur['filed']} 제출 · {cur['scope']} · {label}"]
    info.extend(f"{title} {cur[k]/unit:,.1f}" for k,title in [('sales','매출'),('profit','순익'),
            ('cfo','영업CF'),('cfi','투자CF'),('cff','재무CF'),('inventory','재고')] if k in cur)
    if 'ppe' in cur and 'intangible' not in cur:
        info.append('취득지출은 공시된 유형자산만 포함')
    return ' · '.join(info)

