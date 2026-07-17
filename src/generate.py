#!/usr/bin/env python3
"""Build an offline, escaped, two-sheet HTML personal newspaper."""

from __future__ import annotations

import html
import argparse
import json
import re
import unicodedata
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "content" / "sample-edition.json"
OUTPUT_HTML = ROOT / "output" / "html" / "personal-daily.html"
CONTENT_QA = ROOT / "output" / "qa" / "content.json"


def esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def normalize_title(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).casefold().replace("&", " and ")
    value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def collect_ids(value: object, found: list[str]) -> None:
    if isinstance(value, dict):
        if "id" in value:
            found.append(str(value["id"]))
        for child in value.values():
            collect_ids(child, found)
    elif isinstance(value, list):
        for child in value:
            collect_ids(child, found)


def display_movies(movies: dict) -> tuple[list[dict], list[dict]]:
    primary, secondary = movies["theatres"]
    primary_titles = {normalize_title(film["title"]) for film in primary["films"]}
    primary_display = [film for film in primary["films"] if film.get("selected")]
    secondary_display = [
        film for film in secondary["films"]
        if film.get("selected") and normalize_title(film["title"]) not in primary_titles
    ]
    if not secondary_display:
        raise ValueError("Secondary-theatre exclusion left no useful listings")
    overlap = primary_titles & {normalize_title(film["title"]) for film in secondary_display}
    if overlap:
        raise ValueError(f"Secondary theatre contains primary-theatre titles: {sorted(overlap)}")
    return primary_display, secondary_display


def validate(data: dict, *, output_html: Path = OUTPUT_HTML) -> dict:
    ids: list[str] = []
    collect_ids(data, ids)
    duplicates = sorted({item for item in ids if ids.count(item) > 1})
    if duplicates:
        raise ValueError(f"Duplicate content IDs: {duplicates}")
    if any(not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", item) for item in ids):
        raise ValueError("Every content ID must be lowercase kebab-case ASCII")
    evidence_map = data.get("evidence_map")
    if not isinstance(evidence_map, dict):
        raise ValueError("Content requires an evidence_map")
    missing_evidence = sorted(set(ids) - evidence_map.keys())
    extra_evidence = sorted(evidence_map.keys() - set(ids))
    if missing_evidence or extra_evidence:
        raise ValueError(f"Evidence map mismatch; missing={missing_evidence}, extra={extra_evidence}")
    for content_id, fact_ids in evidence_map.items():
        if not isinstance(fact_ids, list) or not fact_ids or any(
            not isinstance(fact_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", fact_id)
            for fact_id in fact_ids
        ):
            raise ValueError(f"Invalid evidence links for {content_id}")

    token_usage = data.get("meta", {}).get("token_usage")
    if not isinstance(token_usage, dict):
        raise ValueError("Edition metadata requires reconciled token_usage")
    if token_usage.get("status") not in {"measured", "mixed", "estimated"}:
        raise ValueError("Token usage status must be measured, mixed, or estimated")
    if not isinstance(token_usage.get("total_tokens"), int) or token_usage["total_tokens"] < 0:
        raise ValueError("Token usage total must be a non-negative integer")
    if not all(isinstance(token_usage.get(key), str) and token_usage[key].strip() for key in ("display", "basis", "reconciled_at")):
        raise ValueError("Token usage requires display, basis, and reconciled_at values")

    rendered = json.dumps(data, ensure_ascii=False)
    time_system = data.get("meta", {}).get("time_format", "24-hour")
    if time_system not in {"24-hour", "12-hour"}:
        raise ValueError(f"Unsupported time format: {time_system}")
    forbidden_time = re.compile(r"\b(?:A\.?M\.?|P\.?M\.?|NOON|MIDNIGHT)\b", re.I)
    if time_system == "24-hour" and forbidden_time.search(rendered):
        raise ValueError("12-hour time language found; use 24-hour times")
    for time_value in re.findall(r"(?<![\d:])\d{1,2}:\d{2}(?!\d)", rendered):
        valid_24 = re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", time_value)
        valid_12 = re.fullmatch(r"(?:0?[1-9]|1[0-2]):[0-5]\d", time_value)
        if not valid_24 and not (time_system == "12-hour" and valid_12):
            raise ValueError(f"Invalid time: {time_value}")

    weather = data["page1"]["weather"]
    if [item["label"] for item in weather["glances"]] != ["TODAY", "TONIGHT", "TOMORROW"]:
        raise ValueError("Weather glances must be Today, Tonight, Tomorrow")
    if len(weather["days"]) != 7:
        raise ValueError("Weather/calendar rail must contain exactly seven days")
    full_days = {"MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"}
    for day in weather["days"]:
        if day["day"] not in full_days:
            raise ValueError(f"Calendar day is not a full name: {day['day']}")
        saw_time = False
        previous = "00:00"
        for event in day["events"]:
            start = event.get("start_time")
            if start:
                if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start):
                    raise ValueError(f"Calendar start_time must be canonical 24-hour time: {start}")
                saw_time = True
                if start < previous:
                    raise ValueError(f"Timed events are not sorted for {day['day']}")
                previous = start
            elif saw_time:
                raise ValueError(f"Untimed event follows timed event for {day['day']}")

    if len(data["page2"]["people"]["items"]) != 4:
        raise ValueError("The people grid requires exactly four items")
    project_root = output_html.resolve().parents[2]
    for image_value in [
        data["page1"]["observance"]["image"],
        *(item["image"] for item in data["page2"]["people"]["items"]),
    ]:
        if re.match(r"(?:https?:)?//", image_value, re.I):
            raise ValueError(f"Remote image is not allowed: {image_value}")
        asset = (output_html.parent / image_value).resolve()
        if not asset.is_relative_to(project_root) or not asset.is_file():
            raise ValueError(f"Missing or out-of-tree image: {image_value}")

    primary_display, secondary_display = display_movies(data["page1"]["movies"])
    return {
        "content_id_count": len(ids),
        "content_ids_unique": True,
        "evidence_links_complete": True,
        "primary_rendered_titles": [film["title"] for film in primary_display],
        "secondary_rendered_titles": [film["title"] for film in secondary_display],
        "theatre_overlap": [],
        "time_system": time_system,
        "calendar_full_day_names": True,
        "seven_day_calendar": True,
        "local_images": True,
        "token_usage": {"total_tokens": token_usage["total_tokens"], "status": token_usage["status"]},
    }


CSS = r"""
@font-face{font-family:"Instrument Serif";src:url("__FONT_ROOT__/InstrumentSerif-Regular.ttf") format("truetype");font-style:normal;font-weight:400;font-display:block}
@font-face{font-family:"Instrument Serif";src:url("__FONT_ROOT__/InstrumentSerif-Italic.ttf") format("truetype");font-style:italic;font-weight:400;font-display:block}
@font-face{font-family:"Tinos";src:url("__FONT_ROOT__/Tinos-Regular.ttf") format("truetype");font-style:normal;font-weight:400;font-display:block}
@font-face{font-family:"Tinos";src:url("__FONT_ROOT__/Tinos-Italic.ttf") format("truetype");font-style:italic;font-weight:400;font-display:block}
:root{--paper:#fff;--ink:#000;--gutter:12px;--heavy:3px solid var(--ink);--fine:1px solid var(--ink);--hair:1px solid var(--ink);--source:1px dotted var(--ink)}
*{box-sizing:border-box;font-synthesis:none}
html,body{margin:0;padding:0;background:#d9d9d9;color:var(--ink)}
body{font-family:"Tinos",serif}
.preview-note{width:8.5in;margin:16px auto 6px;font:11px/1.3 Helvetica,Arial,sans-serif;letter-spacing:.03em}
.pages{display:flex;flex-direction:column;gap:24px;align-items:center;padding:0 0 24px}
.page{position:relative;width:8.5in;height:11in;overflow:hidden;background:var(--paper);padding:.30in .375in .25in;display:flex;flex-direction:column;box-shadow:0 2px 14px #777}
.master-grid{display:none;position:absolute;z-index:50;inset:.30in .375in .25in;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:var(--gutter);pointer-events:none}
.master-grid span{outline:1px solid #000}
html.grid-overlay .master-grid{display:grid}
.nameplate{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:var(--gutter);align-items:end;padding:0 0 7px;border-bottom:var(--heavy);flex:none}
.nameplate-title{grid-column:span 8;font:400 44px/.95 "Instrument Serif",serif;letter-spacing:-.025em}
.nameplate-meta{grid-column:span 4;text-align:right;font:400 6.5pt/1.25 Helvetica,Arial,sans-serif;letter-spacing:.045em;text-transform:uppercase}
.nameplate.compact{padding-bottom:5px}
.nameplate.compact .nameplate-title{font-size:23px;grid-column:span 7}
.nameplate.compact .nameplate-meta{grid-column:span 5}
.band{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:var(--gutter);border-top:var(--fine);padding:8px 0 7px;flex:none;min-width:0}
.band.after-heavy{border-top:0}
.module{min-width:0;position:relative;display:flex;flex-direction:column}
.span-3{grid-column:span 3}.span-4{grid-column:span 4}.span-6{grid-column:span 6}.span-8{grid-column:span 8}.span-12{grid-column:span 12}
.vsep:before{content:"";position:absolute;top:0;bottom:0;left:-7px;border-left:var(--hair)}
.kicker{font:400 6.5pt/1.05 Helvetica,Arial,sans-serif;letter-spacing:.08em;text-transform:uppercase;margin:0 0 4px}
.headline{font:400 16pt/.98 "Instrument Serif",serif;text-wrap:balance;margin:0 0 3px}
.headline.lead{font-size:27pt;line-height:.93;letter-spacing:-.012em}
.headline.work{font-size:20pt}
.headline.small{font-size:12.5pt;line-height:1}
.headline.tiny{font-size:10.7pt;line-height:1}
.deck{font:italic 8.1pt/1.12 "Tinos",serif;margin:0 0 5px}
.body-copy{font:400 7.45pt/1.14 "Tinos",serif;margin:0 0 5px}
.body-copy.small{font-size:6.8pt;line-height:1.12}
.agate{font:400 6pt/1.15 Helvetica,Arial,sans-serif;letter-spacing:.025em}
.source{border-top:var(--source);padding-top:3px;margin-top:5px;font:400 5.5pt/1.1 Helvetica,Arial,sans-serif;text-transform:uppercase;letter-spacing:.018em}
.weather-band{padding-top:9px;padding-bottom:8px}
.weather-story .deck{font-size:8.7pt;margin-top:2px}
.weather-story .body-copy{font-size:7.8pt;line-height:1.17;max-width:95%}
.weather-rail{justify-content:space-between}
.nowcast{display:grid;grid-template-columns:auto 1fr;column-gap:8px;align-items:end;margin-bottom:4px}
.nowcast-value{font:400 30pt/.78 "Instrument Serif",serif}
.nowcast-label{font:400 6pt/1.08 Helvetica,Arial,sans-serif;letter-spacing:.06em}
.forecast-row{display:grid;grid-template-columns:24px 1fr auto;gap:5px;align-items:center;margin-top:2px}
.weather-glyph{font:400 17px/1 Helvetica,Arial,sans-serif;text-align:center}
.forecast-label{font:400 5.6pt/1.05 Helvetica,Arial,sans-serif;letter-spacing:.04em}
.forecast-temp{font:400 12pt/1 Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.calendar-band{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));column-gap:0;padding:0;min-height:137px}
.calendar-day{padding:7px 5px 6px;position:relative;min-width:0}
.calendar-day.vsep:before{left:0}
.dayline{display:flex;justify-content:space-between;gap:2px;font:400 5.8pt/1 Helvetica,Arial,sans-serif;letter-spacing:.035em}
.day-condition{text-align:center;font:400 5.2pt/1.05 Helvetica,Arial,sans-serif;min-height:16px;margin:5px 0 2px}
.day-weather{display:flex;justify-content:space-between;gap:3px;font:400 5.3pt/1.05 Helvetica,Arial,sans-serif;margin-bottom:4px;font-variant-numeric:tabular-nums}
.calendar-event{font:400 5.4pt/1.12 Helvetica,Arial,sans-serif;margin-top:2px}
.calendar-event .emphasis{font-weight:700}
.work-wire-band{padding-top:8px;padding-bottom:8px}
.work-items{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));column-gap:var(--gutter);margin-top:5px}
.work-item{position:relative;min-width:0}
.work-item.vsep:before{left:-7px}
.item-label{font:400 5.8pt/1.08 Helvetica,Arial,sans-serif;letter-spacing:.04em;margin-bottom:3px}
.counts{font:400 6pt/1.2 Helvetica,Arial,sans-serif;letter-spacing:.045em;margin-top:5px}
.inside{font:400 5.9pt/1.2 Helvetica,Arial,sans-serif;letter-spacing:.035em;margin-top:5px;text-transform:uppercase}
.inside-label{font-size:7pt;letter-spacing:.09em;margin-right:5px}
.wire-story+.wire-story{margin-top:5px}
.wire-story .headline{margin-bottom:2px}
.wire-story .source{margin-top:3px}
.bottom-band{padding-top:8px;flex:none;min-height:0}
.observance-art{height:142px;width:100%;background-repeat:no-repeat;background-position:center;background-size:contain;margin:3px 0 5px}
.observance .body-copy{font-size:6.75pt;line-height:1.12}
.observance .deck,.movies .deck,.money .deck{font-size:7.3pt}
.credit{font:400 5.3pt/1.1 Helvetica,Arial,sans-serif;margin-top:2px}
.theatre{margin-top:5px}
.theatre-name{font:400 6.3pt/1 Helvetica,Arial,sans-serif;letter-spacing:.07em;margin-bottom:3px}
.film{font:400 6.45pt/1.15 "Tinos",serif;margin:1px 0}
.film-title{font-family:"Instrument Serif",serif;font-weight:400;font-size:8.2pt}
.figures{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:7px 0 4px}
.figure-value{font:400 15pt/1 "Instrument Serif",serif;font-variant-numeric:tabular-nums}
.figure-label{font:400 5.5pt/1.1 Helvetica,Arial,sans-serif;letter-spacing:.035em;margin-top:2px}
.money .status{font:400 5.7pt/1.15 Helvetica,Arial,sans-serif;letter-spacing:.025em}
.folio{border-top:var(--heavy);padding-top:6px;margin-top:auto;display:grid;grid-template-columns:minmax(0,1.25fr) auto minmax(0,1fr);gap:9px;align-items:end;font:400 5.25pt/1 Helvetica,Arial,sans-serif;letter-spacing:.035em;text-transform:uppercase;flex:none}
.folio span:nth-child(2){font-weight:700;white-space:nowrap;text-align:center}.folio span:last-child{text-align:right}
.people-band{padding-top:8px;padding-bottom:8px;min-height:310px}
.people-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));column-gap:var(--gutter);margin-top:5px}
.person{grid-column:span 3;position:relative;min-width:0}
.person-hedcut{width:100%;height:112px;background-repeat:no-repeat;background-position:left center;background-size:contain;margin-bottom:4px}
.person .headline{margin-top:3px}.relationship{font-size:5.2pt;line-height:1.05;min-height:11px}
.page2-mid{padding-top:8px;padding-bottom:8px;min-height:275px}
.note-columns{display:grid;grid-template-columns:1.55fr 1fr;gap:var(--gutter);margin-top:4px}
.note-column{position:relative}.note-column.vsep:before{left:-7px}
.list-label{font:400 5.8pt/1.05 Helvetica,Arial,sans-serif;letter-spacing:.05em;margin-bottom:2px}
.dash-list{list-style:none;padding:0;margin:0 0 5px;font:400 6.75pt/1.16 "Tinos",serif}
.dash-list li:before{content:"- ";white-space:pre}
.job{position:relative;margin-top:4px}
.job-meta{display:flex;justify-content:space-between;gap:6px;font:400 5.6pt/1.05 Helvetica,Arial,sans-serif;letter-spacing:.04em}
.job .headline{margin:2px 0 0}
.page2-bottom{padding-top:8px;flex:none;min-height:280px}
.city-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px var(--gutter);margin-top:4px;position:relative}
.city-grid:before{content:"";position:absolute;top:0;bottom:0;left:calc(50% - .5px);border-left:var(--hair)}
.city-item{position:relative}
.city-item .headline{margin-bottom:2px}
.wire-bottom .wire-story+.wire-story{margin-top:7px}
.people-band>.module>.source,.page2-mid>.module>.source,.page2-bottom>.module>.source{margin-top:auto}
@page{size:Letter;margin:0}
@media print{
  html,body{background:#fff}
  .preview-note{display:none}
  .pages{display:block;padding:0}
  .page{box-shadow:none;break-after:page;margin:0}
  .page:last-child{break-after:auto}
  .master-grid{display:none!important}
}
"""


QA_SCRIPT = r"""
(() => {
  const params = new URLSearchParams(location.search);
  if (params.get('gridOverlay') === '1') document.documentElement.classList.add('grid-overlay');
  const paper = params.get('paperColor');
  if (paper && /^#[0-9a-f]{6}$/i.test(paper)) document.documentElement.style.setProperty('--paper', paper);
  window.addEventListener('load', async () => {
    await document.fonts.ready;
    const pages = [...document.querySelectorAll('.page')];
    const rounded = n => Math.round(n * 100) / 100;
    const pageBoxes = pages.map(page => {
      const r = page.getBoundingClientRect();
      return {page: page.dataset.page, width: rounded(r.width), height: rounded(r.height), scrollWidth: page.scrollWidth, scrollHeight: page.scrollHeight};
    });
    const outOfBounds = [];
    const overflow = [];
    for (const page of pages) {
      const pr = page.getBoundingClientRect();
      for (const node of page.querySelectorAll('[data-module-id]')) {
        const r = node.getBoundingClientRect();
        if (r.left < pr.left - .5 || r.top < pr.top - .5 || r.right > pr.right + .5 || r.bottom > pr.bottom + .5) outOfBounds.push(node.dataset.moduleId);
        if (node.scrollWidth > node.clientWidth + 1 || node.scrollHeight > node.clientHeight + 1) overflow.push(node.dataset.moduleId);
      }
      if (page.scrollWidth > page.clientWidth + 1 || page.scrollHeight > page.clientHeight + 1) overflow.push(`page-${page.dataset.page}`);
    }
    const ids = [...document.querySelectorAll('[data-content-id]')].map(n => n.dataset.contentId);
    const duplicates = [...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))];
    const qa = {
      pageCount: pages.length,
      pageBoxes,
      outOfBounds,
      overflow,
      duplicateContentIds: duplicates,
      fonts: {
        instrumentSerif: document.fonts.check('12px "Instrument Serif"'),
        tinos: document.fonts.check('12px "Tinos"'),
        helvetica: document.fonts.check('12px Helvetica')
      },
      headlineWeights: [...document.querySelectorAll('.headline,.nameplate-title,.film-title')].map(n => getComputedStyle(n).fontWeight),
      emphasizedTimes: [...document.querySelectorAll('.emphasis')].map(n => n.textContent.trim())
    };
    qa.agateFamilies = [...document.querySelectorAll('.source,.credit')].map(n => getComputedStyle(n).fontFamily);
    qa.folioGaps = pages.map(page => {
      const folio = page.querySelector('.folio').getBoundingClientRect();
      const bands = [...page.querySelectorAll(':scope > .band')];
      const lastBand = bands[bands.length - 1].getBoundingClientRect();
      return {page: page.dataset.page, gap: rounded(folio.top - lastBand.bottom)};
    });
    window.__PERSONAL_DAILY_QA = qa;
    const holder = document.getElementById('qa-json');
    holder.textContent = JSON.stringify(qa);
    holder.dataset.ready = 'true';
  }, {once:true});
})();
"""


def content_attrs(item: dict) -> str:
    return f' data-content-id="{esc(item["id"])}"' if item.get("id") else ""


def source_line(value: str) -> str:
    return f'<div class="source">{esc(value)}</div>'


def render_calendar(days: list[dict]) -> str:
    cells = []
    for index, day in enumerate(days):
        events = []
        for event in day["events"]:
            if event.get("start_time"):
                time_class = ' class="emphasis"' if event.get("emphasis") else ""
                display_time = event.get("display_time", event["start_time"])
                event_text = f'<span{time_class}>{esc(display_time)}</span> {esc(event["text"])}'
            else:
                event_text = esc(event["text"])
            events.append(f'<div class="calendar-event"{content_attrs(event)}>{event_text}</div>')
        sep = " vsep" if index else ""
        cells.append(f'''<div class="calendar-day{sep}" data-module-id="calendar-{index + 1}">
          <div class="dayline"><span>{esc(day['day'])}</span><span>{esc(day['date'])}</span></div>
          <div class="day-condition">{esc(day['condition'])}</div>
          <div class="day-weather"><span>H {esc(day['high'])} / L {esc(day['low'])} C</span><span>RAIN {esc(day['rain'])}</span></div>
          {''.join(events)}
        </div>''')
    return "".join(cells)


def render_wire(items: list[dict], *, small: bool = True) -> str:
    stories = []
    for item in items:
        head_class = "headline small" if small else "headline"
        stories.append(f'''<article class="wire-story"{content_attrs(item)} data-module-id="{esc(item['id'])}">
          <h3 class="{head_class}">{esc(item['headline'])}</h3>
          <p class="body-copy small">{esc(item['body'])}</p>
          {source_line(item['source'])}
        </article>''')
    return "".join(stories)


def render_movies(movies: dict) -> str:
    city_display, webster_display = display_movies(movies)
    theatres = [(movies["theatres"][0], city_display), (movies["theatres"][1], webster_display)]
    blocks = []
    for theatre, films in theatres:
        rows = "".join(
            f'<div class="film"{content_attrs(film)}><span class="film-title">{esc(film["title"])}</span> {esc(film["times"])}</div>'
            for film in films
        )
        blocks.append(f'<div class="theatre" data-theatre-id="{esc(theatre["id"])}"><div class="theatre-name">{esc(theatre["name"])}</div>{rows}</div>')
    return "".join(blocks)


def master_grid() -> str:
    return '<div class="master-grid" aria-hidden="true">' + '<span></span>' * 12 + '</div>'


def render_page_one(data: dict) -> str:
    p = data["page1"]
    weather, work, movies, money, obs = p["weather"], p["work"], p["movies"], p["money"], p["observance"]
    glyphs = {"cloud": "☁︎", "moon": "☽︎", "storm": "⛈︎"}
    forecast = "".join(f'''<div class="forecast-row">
      <div class="weather-glyph">{glyphs[item['glyph']]}</div>
      <div class="forecast-label">{esc(item['label'])}<br>{esc(item['condition'])} · {esc(item['rain'])}</div>
      <div class="forecast-temp">{esc(item['temperature'])}</div>
    </div>''' for item in weather["glances"])
    work_items = "".join(f'''<article class="work-item{' vsep' if i else ''}"{content_attrs(item)} data-module-id="{esc(item['id'])}">
      <div class="item-label">{esc(item['label'])}</div><p class="body-copy">{esc(item['text'])}</p>
    </article>''' for i, item in enumerate(work["items"]))
    figures = "".join(f'<div><div class="figure-value">{esc(item["value"])}</div><div class="figure-label">{esc(item["label"])}</div></div>' for item in money["figures"])
    return f'''<section class="page" data-page="1">
      {master_grid()}
      <header class="nameplate" data-module-id="page1-nameplate">
        <div class="nameplate-title">{esc(data['meta']['title'])}</div>
        <div class="nameplate-meta">{esc(data['meta']['date'])}<br>{esc(data['meta']['place'])} / {esc(data['meta']['edition'])}<br>DATA CUT {esc(data['meta']['cutoff'])} / {esc(data['meta']['units'])}</div>
      </header>
      <section class="band after-heavy weather-band" data-module-id="weather-band">
        <article class="module span-8 weather-story"{content_attrs(weather)} data-module-id="{esc(weather['id'])}">
          <div class="kicker">{esc(weather['kicker'])}</div><h1 class="headline lead">{esc(weather['headline'])}</h1>
          <p class="deck">{esc(weather['deck'])}</p><p class="body-copy">{esc(weather['body'])}</p>{source_line(weather['source'])}
        </article>
        <aside class="module span-4 vsep weather-rail" data-module-id="weather-rail">
          <div class="nowcast"><div class="nowcast-value">{esc(weather['nowcast']['value'])}</div><div class="nowcast-label">{esc(weather['nowcast']['label'])}<br>{esc(weather['nowcast']['status'])} · {esc(weather['nowcast']['time'])}</div></div>{forecast}
        </aside>
      </section>
      <section class="band calendar-band" data-module-id="seven-day-calendar">{render_calendar(weather['days'])}</section>
      <section class="band work-wire-band" data-module-id="work-wire-band">
        <article class="module span-8"{content_attrs(work)} data-module-id="{esc(work['id'])}">
          <div class="kicker">{esc(work['kicker'])}</div><h2 class="headline work">{esc(work['headline'])}</h2><p class="deck">{esc(work['deck'])}</p>
          <div class="work-items">{work_items}</div><div class="counts">{esc(work['counts'])}</div>{source_line(work['source'])}
          <div class="inside"><span class="inside-label">INSIDE</span>{esc(work['inside'])}</div>
        </article>
        <aside class="module span-4 vsep" data-module-id="wire-rail"><div class="kicker">{esc(p['wire']['kicker'])}</div>{render_wire(p['wire']['items'])}</aside>
      </section>
      <section class="band bottom-band" data-module-id="page1-bottom-band">
        <article class="module span-4 observance"{content_attrs(obs)} data-module-id="{esc(obs['id'])}">
          <div class="kicker">{esc(obs['kicker'])}</div><h2 class="headline">{esc(obs['headline'])}</h2><p class="deck">{esc(obs['deck'])}</p>
          <div class="observance-art" role="img" aria-label="{esc(obs['image_alt'])}" style="background-image:url('{esc(obs['image'])}')"></div>
          <p class="body-copy">{esc(obs['body'])}</p><div class="credit">{esc(obs['credit'])}</div>{source_line(obs['source'])}
        </article>
        <article class="module span-4 vsep movies"{content_attrs(movies)} data-module-id="{esc(movies['id'])}">
          <div class="kicker">{esc(movies['kicker'])}</div><h2 class="headline">{esc(movies['headline'])}</h2><p class="deck">{esc(movies['deck'])}</p>{render_movies(movies)}{source_line(movies['source'])}
        </article>
        <article class="module span-4 vsep money"{content_attrs(money)} data-module-id="{esc(money['id'])}">
          <div class="kicker">{esc(money['kicker'])}</div><h2 class="headline">{esc(money['headline'])}</h2><p class="deck">{esc(money['deck'])}</p><p class="body-copy">{esc(money['body'])}</p>
          <div class="figures">{figures}</div><div class="status">{esc(money['status'])}</div>{source_line(money['source'])}
        </article>
      </section>
      <footer class="folio" data-module-id="page1-folio"><span>{esc(data['meta']['footer_tagline'])}</span><span>{esc(data['meta']['token_usage']['display'])}</span><span>{esc(data['meta']['title'])} / 1 OF 2 / {esc(data['meta']['cutoff'])}</span></footer>
    </section>'''


def render_people(people: dict) -> str:
    cards = []
    for index, item in enumerate(people["items"]):
        cards.append(f'''<article class="person{' vsep' if index else ''}"{content_attrs(item)} data-module-id="{esc(item['id'])}">
          <div class="person-hedcut" role="img" aria-label="Hedcut portrait of {esc(item['name'])}" style="background-image:url('{esc(item['image'])}')"></div>
          <h2 class="headline small">{esc(item['name'])}</h2><div class="relationship agate">{esc(item['relationship'])}</div>
          <h3 class="headline tiny">{esc(item['headline'])}</h3><p class="body-copy small">{esc(item['body'])}</p>
        </article>''')
    return "".join(cards)


def render_page_two(data: dict) -> str:
    p = data["page2"]
    people, note, jobs, city = p["people"], p["daily_note"], p["jobs"], p["city"]
    note_sections = []
    for index, section in enumerate(note["sections"]):
        items = "".join(f'<li{content_attrs(item)}>{esc(item["text"])}</li>' for item in section["items"])
        note_sections.append(f'<div class="list-label">{esc(section["label"])}</div><ul class="dash-list">{items}</ul>')
    jobs_html = "".join(f'''<article class="job"{content_attrs(item)} data-module-id="{esc(item['id'])}">
      <div class="job-meta"><span>{esc(item['employer'])}</span><span>{esc(item['salary'])}</span></div><h3 class="headline tiny">{esc(item['role'])}</h3><p class="body-copy small">{esc(item['detail'])}</p>
    </article>''' for item in jobs["items"])
    city_html = "".join(f'''<article class="city-item"{content_attrs(item)} data-module-id="{esc(item['id'])}">
      <h3 class="headline small">{esc(item['name'])}</h3><div class="item-label">{esc(item['type'])}</div><div class="agate">{esc(item['detail'])}</div>
    </article>''' for item in city["items"])
    return f'''<section class="page" data-page="2">
      {master_grid()}
      <header class="nameplate compact" data-module-id="page2-nameplate"><div class="nameplate-title">{esc(data['meta']['title'])}</div><div class="nameplate-meta">{esc(data['meta']['date'])}<br>PAGE 2 / DATA CUT {esc(data['meta']['cutoff'])}</div></header>
      <section class="band after-heavy people-band" data-module-id="people-band"><div class="module span-12"><div class="kicker">{esc(people['kicker'])}</div><p class="deck">{esc(people['deck'])}</p><div class="people-grid">{render_people(people)}</div>{source_line(people['source'])}</div></section>
      <section class="band page2-mid" data-module-id="page2-middle-band">
        <article class="module span-6"{content_attrs(note)} data-module-id="{esc(note['id'])}"><div class="kicker">{esc(note['kicker'])}</div><h2 class="headline">{esc(note['headline'])}</h2><p class="deck">{esc(note['deck'])}</p>
          <div class="note-columns"><div class="note-column">{note_sections[0]}</div><div class="note-column vsep">{''.join(note_sections[1:])}</div></div>{source_line(note['source'])}</article>
        <article class="module span-6 vsep"{content_attrs(jobs)} data-module-id="{esc(jobs['id'])}"><div class="kicker">{esc(jobs['kicker'])}</div><p class="deck">{esc(jobs['deck'])}</p>{jobs_html}{source_line(jobs['source'])}</article>
      </section>
      <section class="band page2-bottom" data-module-id="page2-bottom-band">
        <article class="module span-6"{content_attrs(city)} data-module-id="{esc(city['id'])}"><div class="kicker">{esc(city['kicker'])}</div><h2 class="headline">{esc(city['headline'])}</h2><p class="deck">{esc(city['deck'])}</p><div class="city-grid">{city_html}</div>{source_line(city['source'])}</article>
        <aside class="module span-6 vsep wire-bottom" data-module-id="more-wire"><div class="kicker">{esc(p['more_wire']['kicker'])}</div>{render_wire(p['more_wire']['items'], small=False)}</aside>
      </section>
      <footer class="folio" data-module-id="page2-folio"><span>{esc(data['meta']['footer_tagline'])}</span><span>{esc(data['meta']['token_usage']['display'])}</span><span>{esc(data['meta']['title'])} / 2 OF 2 / {esc(data['meta']['cutoff'])}</span></footer>
    </section>'''


def generate(
    *,
    content_path: Path = CONTENT,
    output_html: Path = OUTPUT_HTML,
    content_qa_path: Path = CONTENT_QA,
) -> dict:
    data = json.loads(content_path.read_text(encoding="utf-8"))
    content_qa = validate(data, output_html=output_html)
    document = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file: data:; style-src 'unsafe-inline'; font-src 'self' file:; script-src 'unsafe-inline'; connect-src 'none'; object-src 'none'; base-uri 'none'">
<title>{esc(data['meta']['title'])} - {esc(data['meta']['date'])}</title><style>{CSS}</style></head>
<body><div class="preview-note">PRINT-FAITHFUL LETTER PREVIEW / gridOverlay=1 toggles the 12-unit grid / paperColor=%23ffffff sets paper</div>
<main class="pages">{render_page_one(data)}{render_page_two(data)}</main><pre id="qa-json" hidden></pre><script>{QA_SCRIPT}</script></body></html>'''
    output_document = document.replace("__FONT_ROOT__", "../../assets/fonts")
    if re.search(r'''(?:src|href)=["'](?:https?:)?//''', output_document, re.I):
        raise ValueError("Remote resource found in generated HTML")
    output_html.parent.mkdir(parents=True, exist_ok=True)
    output_html.write_text(output_document, encoding="utf-8")
    content_qa_path.parent.mkdir(parents=True, exist_ok=True)
    content_qa_path.write_text(json.dumps(content_qa, indent=2) + "\n", encoding="utf-8")
    return content_qa


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--content", type=Path, default=CONTENT)
    parser.add_argument("--output-html", type=Path, default=OUTPUT_HTML)
    parser.add_argument("--qa", type=Path, default=CONTENT_QA)
    args = parser.parse_args()
    print(json.dumps(generate(content_path=args.content, output_html=args.output_html, content_qa_path=args.qa), indent=2))
