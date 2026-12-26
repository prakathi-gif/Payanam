"""The plan as a PDF to download. It is a plan, not a ticket or a booking."""
import unicodedata
from datetime import date, timedelta
from itertools import groupby

from fpdf import FPDF

from .core.models import Item, Trip
from .core.overview import overview
from .core.plans import describe, look_up

GREY, GREEN, BLACK = (95, 95, 95), (11, 114, 101), (25, 25, 25)


def _safe(text: str) -> str:
    """The built-in PDF fonts know Latin letters only."""
    text = text.replace("₹", "Rs ").replace("’", "'").replace("–", "-")
    try:
        text.encode("latin-1")
        return text
    except UnicodeEncodeError:
        return unicodedata.normalize("NFKD", text).encode("latin-1", "ignore").decode("latin-1")


def money(amount: float) -> str:
    whole = f"{round(amount)}"
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "Rs " + ",".join([*groups, tail])


def _hours(minutes: int) -> str:
    return f"{minutes // 60} h {minutes % 60:02d} min"


class _Page(FPDF):
    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", size=8)
        self.set_text_color(*GREY)
        self.cell(0, 5, f"Payanam travel plan. Nothing is booked. Page {self.page_no()} of {{nb}}", align="C")


def _line(pdf: FPDF, text: str, size: float = 10, bold: bool = False, colour=BLACK, height: float = 5, gap: float = 0, indent: float = 0):
    pdf.set_font("Helvetica", "B" if bold else "", size)
    pdf.set_text_color(*colour)
    pdf.set_x(pdf.l_margin + indent)
    pdf.multi_cell(pdf.epw - indent, height, _safe(text), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(gap)


def _heading(pdf: FPDF, text: str):
    if pdf.will_page_break(25):
        pdf.add_page()
    pdf.ln(3)
    _line(pdf, text, 13, True, GREEN, 7, 1)


def _stop(pdf: FPDF, item: Item, start):
    if pdf.will_page_break(16):
        pdf.add_page()
    top = pdf.get_y()
    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(*BLACK)
    when = f"{start:%H:%M}" if item.type == "hotel" else f"{item.start:%H:%M} - {item.end:%H:%M}"
    pdf.cell(28, 5, when)
    if item.cost:
        pdf.set_xy(pdf.w - pdf.r_margin - 30, top)
        pdf.cell(30, 5, money(item.cost), align="R")
    pdf.set_xy(pdf.l_margin + 28, top)
    pdf.set_font("Helvetica", "B", 10)
    pdf.multi_cell(pdf.epw - 60, 5, _safe(item.name), new_x="LMARGIN", new_y="NEXT", align="L")
    if item.type == "transport":
        about = "Example times, door to door, in local time" if item.source == "estimated" else "Simulated service"
        if item.end.date() != item.start.date():
            about += f". Arrives {item.end:%a %d %b}"
    elif item.type == "hotel":
        about = f"Check out by {item.end:%H:%M on %a %d %b}. " + (item.price_note or "Simulated hotel")
    else:
        about = item.city
    _line(pdf, about, 9, colour=GREY, height=4.5, gap=2, indent=28)


def trip_pdf(trip: Trip) -> bytes:
    pdf = _Page()
    pdf.set_margins(18, 16)
    pdf.set_auto_page_break(True, 18)
    pdf.set_title("Payanam travel plan")
    pdf.add_page()
    items = sorted((i for i in trip.items if i.active), key=lambda i: (trip.shown_start(i) - timedelta(minutes=i.start_offset), i.type == "hotel"))
    cities = list(dict.fromkeys(i.city for i in items if i.type == "activity"))
    _line(pdf, f"Your trip to {' and '.join(cities)}" if cities else "Your trip", 20, True, height=9, gap=1)
    people = f"{trip.people} {'person' if trip.people == 1 else 'people'}"
    _line(pdf, f"{items[0].start:%d %B %Y} to {items[-1].end:%d %B %Y}, {people}. Plan version {trip.version}.", colour=GREY)
    _line(pdf, f"Estimated total {money(trip.total)} of a {money(trip.rules.budget)} budget", 12, True, height=7, gap=1)
    split = [(name, sum(i.cost for i in trip.items if i.type == kind)) for name, kind in
             (("Travel", "transport"), ("Hotels", "hotel"), ("Entry fees we know", "activity"))]
    _line(pdf, ". ".join(f"{name}: {money(cost)}" for name, cost in split if cost) + ".")

    plan = describe(trip)
    low, high = plan["food_cost"]
    _line(pdf, f"{plan['seats']}, {plan['stay'].lower()}, {plan['food'].lower()}. Food is extra: about {money(low)} to {money(high)} for everyone.")

    glance = overview(trip)
    if glance["stops"]:
        _heading(pdf, "Your route")
        for s in glance["stops"]:
            _line(pdf, f"{s['city']}: {s['nights']} night{'s' * (s['nights'] != 1)}, "
                       f"{date.fromisoformat(s['arrive']):%d %b} to {date.fromisoformat(s['leave']):%d %b}")
        _line(pdf, f"Travel days: {glance['travel_days']}. Full days to explore: {glance['stay_days']}, "
                   f"{len(glance['free_days'])} of them with nothing planned.")

    for day, stops in groupby(items, key=lambda i: trip.shown_start(i).date()):
        _heading(pdf, f"{day:%A, %d %B}")
        for item in stops:
            _stop(pdf, item, trip.shown_start(item))

    names = look_up(trip)
    if names["flights"] or names["hotels"]:
        _heading(pdf, "Flights and hotels to look up")
        for f in names["flights"]:
            _line(pdf, f"{f['name']} ({f['seat']}): {money(f['low'])} to {money(f['high'])} a person", bold=True, height=6)
            for leg in f["links"]:
                if leg["airlines"]:
                    _line(pdf, f"{leg['from']} to {leg['to']}: {', '.join(leg['airlines'])}", indent=4)
        for h in names["hotels"]:
            cost = money(h["low"]) if h["low"] == h["high"] else f"{money(h['low'])} to {money(h['high'])}"
            _line(pdf, f"{h['level']} hotel in {h['city']}: {cost} a room a night", bold=True, height=6)
            if h["names"]:
                _line(pdf, ", ".join(n["name"] + (f" ({n['stars']} stars)" if n["stars"] else "") for n in h["names"]), indent=4)
        _line(pdf, "Real names, but typical prices. Airlines are from a 2014 list. We did not check seats, rooms or each hotel's own price.", 9, colour=GREY)

    if trip.ways:
        _heading(pdf, "Ways to get there")
        for (a, b), ways in groupby(trip.ways, key=lambda w: (w.from_city, w.to_city)):
            _line(pdf, f"{a} to {b}", bold=True, height=6)
            for w in ways:
                how = "By road" if w.mode == "bus" else "By train" if w.mode == "train" else f"Flight via {' and '.join(w.via)}" if w.via else "Direct flight"
                _line(pdf, f"{how}: about {_hours(w.minutes)}, {money(w.price_low)} to {money(w.price_high)} a person one way", indent=4)
            pdf.ln(1)
    _heading(pdf, "Before you go")
    for tip in trip.tips or ["Trains, buses, hotels and prices in this plan are simulated."]:
        _line(pdf, f"- {tip}")
    _line(pdf, "- Check that each place is open, and its hours and entry fee.", gap=2)
    _line(pdf, "Sources: places from Wikidata (CC0) and official pages. Cities from GeoNames (CC BY 4.0). Flight links from "
               "OpenFlights (ODbL). Roads and hotel names from OpenStreetMap contributors (ODbL). Price levels from the World Bank (CC BY 4.0).", 8, colour=GREY, height=4)
    return bytes(pdf.output())
