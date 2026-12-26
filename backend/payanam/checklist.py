"""Writes docs/CITY_DATA_CHECKLIST.md from the city data."""
from .config import ROOT
from .core.places import load_places
from .core.world import is_home


def main() -> None:
    lines = ["# City data to verify by hand", "",
             "Open each link and compare. Fix the JSON in `data/cities/`, then set `verified` to true.",
             "Regenerate with `python -m payanam.checklist`. \"Unknown\" means no official source was found.", ""]
    city = None
    for p in sorted((p for p in load_places().values() if is_home(p.city) and not p.id.startswith("wd-")), key=lambda p: (p.city, p.name)):
        if p.city != city:
            city = p.city
            lines += [f"## {city}", ""]
        hours = ", ".join(f"{a:%H:%M}-{b:%H:%M}" for a, b in p.opening_hours or []) or "**Unknown**"
        closed = "**Unknown**" if p.closed_days is None else ", ".join(p.closed_days) or "none"
        fee = "**Unknown**" if p.entry_fee is None else f"Rs {p.entry_fee:g}"
        where = "**Unknown**" if p.lat is None else f"{p.lat}, {p.lon}"
        lines += [f"- [{'x' if p.verified else ' '}] **{p.name}** (`{p.id}`)",
                  f"  - Hours: {hours}. Closed: {closed}. Fee: {fee}. Coordinates: {where}. Visit length: "
                  + (f"{p.visit_minutes} min" if p.visit_minutes else "**Unknown**")
                  + f". {'Outdoor' if p.outdoor else 'Indoor'} (our assumption)."]
        lines += [f"  - {field}: {url}" for field, url in p.sources.items()]
        if p.note:
            lines.append(f"  - Note: {p.note}")
    (ROOT / "docs" / "CITY_DATA_CHECKLIST.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
