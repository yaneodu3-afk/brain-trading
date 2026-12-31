"""Small-ticket synthetic market. No provider, HTTP, or account calls."""
from datetime import date, datetime, timedelta

from . import demo, league, toss


def seed(book):
    # A separate universe at virtual prices tradable in whole shares below KRW 2,000.
    for i, (market, key, name, _) in enumerate(demo.UNIVERSE):
        price = [940, 1040, 1450, 680, 1230, 970, .82, .68, .72, .95][i]
        bars = []
        day = '2025-01-01'
        while day < book['day']:
            bar = demo.quote(len(bars), key, day, price, market, True)
            bars.append(bar)
            price = bar[1]
            day = demo.day_after(day)
        book['stocks'][key] = dict(name=name, symbol=key, market=market, price=price, bars=bars[-260:],
            research=demo.sample(market, i, price), auto=dict(status='done'))
    book['symbols'] = sorted(book['stocks'])
    league.assess(book)


def advance(book):
    day = demo.day_after(book['day'])
    league.begin(book, day)
    stamp = datetime.fromisoformat(day).replace(hour=15, tzinfo=toss.KST)
    # Synthetic reports and cash-flow alerts are tied to the simulation clock.
    quarter = (stamp.month-1)//3
    year, q = (stamp.year, quarter) if quarter else (stamp.year-1, 4)
    filed = date(stamp.year, 1+3*quarter, 1)
    for i, (key, stock) in enumerate(book['stocks'].items()):
        bar = demo.quote(book['session'], key, day, stock['price'], stock['market'])
        stock['price'] = bar[1]
        stock['bars'] = (stock['bars'] + [bar])[-260:]
        risk = (i + q + year) % 6 == 0
        factor = .82 if risk else (1.09 if i % 2 else 1.02)
        stock['feed'] = dict(checked=stamp.isoformat(), risk='위험 감지' if risk else '미감지')
        stock['forecasts'] = {f'{year}Q{q}':dict(asof=(filed-timedelta(days=30)).isoformat(),sales=100,profit=20)}
        stock['dossier'] = dict(outlook=dict(quarterly=[
            dict(filed=filed.isoformat(),year=year,q=q,sales=100*factor,profit=20*factor),
            dict(year=year-1,q=q,sales=100,profit=20)]))
    league.assess(book)
    # Synthetic macro input is confined to this book.
    return stamp, dict(live=True,exposure=(.8,.7,.8,0)[(book['session']//25)%4])
