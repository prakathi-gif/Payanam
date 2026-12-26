"""Rebuilds data/world from open data:  python -m payanam.world_build

Cities: GeoNames (CC BY 4.0). Airports and routes: OpenFlights (ODbL), whose
routes stop at 2014. Price levels: World Bank (CC BY 4.0).
"""
import csv
import io
import json
import urllib.request
import zipfile
from collections import defaultdict

from .config import DATA

OUT = DATA / "world"
FLIGHTS = "https://raw.githubusercontent.com/jpatokal/openflights/master/data/"
GEONAMES = "https://download.geonames.org/export/dump/"
BANK = "https://api.worldbank.org/v2/country/all/indicator/{}?format=json&mrnev=1&per_page=400"


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "travel-planner"})
    with urllib.request.urlopen(request, timeout=120) as reply:
        return reply.read()


def _save(name: str, value) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("wrote", name, len(value))


def main() -> None:
    raw = zipfile.ZipFile(io.BytesIO(_get(GEONAMES + "cities15000.zip"))).read("cities15000.txt").decode("utf-8")
    cities = []
    for line in raw.splitlines():
        f = line.split("\t")
        if f[7] in ("PPLX", "PPLH", "PPLQ", "PPLW"):  # suburbs and abandoned places
            continue
        cities.append([f[1], f[2], f[8], round(float(f[4]), 4), round(float(f[5]), 4), f[17], int(f[14])])
    _save("cities.json", sorted(cities, key=lambda c: -c[6]))

    ppp, rate = ({r["countryiso3code"]: r["value"] for r in json.loads(_get(BANK.format(i)))[1] if r["value"]}
                 for i in ("PA.NUS.PPP", "PA.NUS.FCRF"))
    countries = {}
    for line in _get(GEONAMES + "countryInfo.txt").decode("utf-8").splitlines():
        if line and not line.startswith("#"):
            f = line.split("\t")
            level = ppp[f[1]] / rate[f[1]] if f[1] in ppp and f[1] in rate else None
            countries[f[0]] = {"name": f[4], "capital": f[5], "price_level": level and round(level, 3)}
    # Countries that share the euro have no exchange rate of their own.
    euro = rate.get("EMU")
    for line in _get(GEONAMES + "countryInfo.txt").decode("utf-8").splitlines():
        f = line.split("\t")
        if len(f) > 10 and f[10] == "EUR" and f[1] in ppp and euro:
            countries[f[0]]["price_level"] = round(ppp[f[1]] / euro, 3)
    _save("countries.json", countries)

    routes = defaultdict(lambda: defaultdict(set))
    for r in csv.reader(io.StringIO(_get(FLIGHTS + "routes.dat").decode("utf-8"))):
        airline, a, b, codeshare, stops = r[0], r[2], r[4], r[6], r[7]
        if codeshare != "Y" and stops == "0" and len(a) == len(b) == 3:
            routes[a][b].add(airline)
    used = {a for a in routes} | {b for to in routes.values() for b in to}
    airports = {}
    for r in csv.reader(io.StringIO(_get(FLIGHTS + "airports.dat").decode("utf-8")), escapechar="\\"):
        if r[4] in used:
            airports[r[4]] = [r[2] or r[1], r[3], round(float(r[6]), 3), round(float(r[7]), 3)]
    _save("airports.json", airports)
    _save("routes.json", {a: {b: len(x) for b, x in to.items() if b in airports}
                          for a, to in routes.items() if a in airports})


if __name__ == "__main__":
    main()
