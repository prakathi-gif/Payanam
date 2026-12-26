# Data, limitations and credits

## What is real and what is simulated

| Data | Status |
|---|---|
| Cities, airports and sights | Real open data: GeoNames, OpenFlights and Wikidata |
| Which airports have a direct flight | Real, but from 2014, so a route may have changed |
| Road distance and driving time | Real: OpenStreetMap data through OSRM |
| Flight and road times, fares, hotel price ranges | Our estimates, from distance and World Bank price levels |
| Railway stations in India | Real: OpenStreetMap. The trains between them, their times and fares are our estimates |
| Weather | Real: Open-Meteo, live or recorded |
| Flight status | Live code for AeroDataBox, tested only with made-up replies so far |
| Trains, buses, flights, hotels and prices between our five home cities | Simulated |
| Opening hours and fees | For the five home cities, from official pages where found, not yet verified by hand. Unknown everywhere else |
| Airline names | Real, from the 2014 list, without airlines we know have closed. They may not fly that route now |
| Hotel names and stars | Real, from OpenStreetMap. The price is a typical range for that level, not the price of that hotel |
| Facts about each place | Real: a short sentence from its Wikipedia article, shown for some places |
| What to eat and buy in a city | Our own list of well-known things for 29 cities, not checked against a source |
| Business class, first class and food costs | Our own assumptions: 3.5 times a normal flight, 2.5 times a normal train |

## Limitations

- Trips of up to 90 days and 5 cities. Long stays can have more days than known sights, so some days are left free. The five home cities (Chennai, Coimbatore, Kochi, Madurai and Rameswaram) have hand-collected data.
- Flight links are from 2014, and no free source gives timetables or real fares. Departure times are examples.
- One travel style applies to the whole group. Different wishes inside a group are not balanced.
- Changing planes is always given 2 hours. Mobility needs are noted, but not checked.
- Trains are offered only inside India, between cities with a railway station within 15 km. We do not know which trains run, so times and fares are estimates from the distance. Visas, food, local travel and insurance are not in the total.
- A city we have not saved needs the internet the first time. 24 popular cities are included. Hotel names may be missing for smaller places.
- The evaluation covers trips between the home cities only, not worldwide trips.
- Many opening hours and fees are unknown, so the plan warns you about them.
- Visits are assumed to take 90 minutes, and city travel 20 km/h.
- There is no food, accessibility or child-specific data. Payanam says so when you ask for it.
- There is no login. By default, the server listens only on your own computer. On a public website, a cookie keeps visitors apart, so someone who clears their cookies loses access to their trips. On a free host, saved trips are also lost when the server restarts.
- Worldwide requests have been tested with the plain rules only, not with the Groq model.
- Langfuse tracing, the Telegram bot and live AeroDataBox checks have not been tried with real accounts.
- The TripTide data was not public when this was built, so its adapter is untested on real records.

## Credits

- Research paper: Priyanshu Karmakar, Soumyabrata Chaudhuri, Shubhojit Mallick, Manish Gupta, Abhik Jana and Shreya Ghosh, *TripTide: A Benchmark for Adaptive Travel Planning under Disruptions*, Findings of ACL 2026. [Paper](https://aclanthology.org/2026.findings-acl.2002.pdf)
- [Weather data by Open-Meteo.com](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We select daily values and add our own "bad weather" flag.
- [Flight data by AeroDataBox](https://aerodatabox.com/)
- Cities: [GeoNames](https://www.geonames.org/), CC BY 4.0. Flight links and airline names: [OpenFlights](https://openflights.org/data), ODbL. Sights: [Wikidata](https://www.wikidata.org/), CC0. Hotel names, railway stations and roads (through [OSRM](https://project-osrm.org/)): data from [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL. Price levels: [World Bank](https://data.worldbank.org/), CC BY 4.0. We select and shorten this data.
- Facts about places: [Wikipedia](https://en.wikipedia.org/), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), one sentence each with a link to the article. We remove text in brackets.
- Photos: [Wikimedia Commons](https://commons.wikimedia.org/), each under its own free licence. The author, licence and link are on the Credits page of the app and stored in `data/world/photos.json` and `frontend/src/ideas.json`. We resize and crop them. The start page photo is the Pamban Bridge by IM3847, CC BY-SA 4.0. The images in the README include these photos.
- Fonts: Catamaran and Mukta Malar, SIL Open Font License. Icons: Google Material Icons, Apache 2.0.
- The sources for each place are listed in [CITY_DATA_CHECKLIST.md](CITY_DATA_CHECKLIST.md)
