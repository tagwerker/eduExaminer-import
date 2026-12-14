"""Streamlit-Oberflaeche "Import eduExaminer": Excel rein, EXZ raus.

    streamlit run app.py

Die Punktelogik liegt in exz/api.py - die App ist nur die Bedienoberflaeche.
"""
from __future__ import annotations

import io
from pathlib import Path

import streamlit as st

from exz.api import (
    BuildError,
    BuildOptions,
    apply_single_auto,
    convert,
    points_for,
)
from exz.excel import AnswerFlagError, LayoutError, read_questions
from exz.scoring import (
    DEFAULT_DECIMALS,
    DEFAULT_ESSAY_POINTS,
    DEFAULT_SINGLE_POINTS,
    DEFAULT_SINGLE_WRONG,
    DEFAULT_TOTAL,
    fmt,
)

HERE = Path(__file__).parent
TEMPLATE = HERE / "vorlage" / "struktur-vorlage.exz"

st.set_page_config(page_title="Import eduExaminer", page_icon="📝",
                   layout="centered")


@st.cache_data(show_spinner=False)
def load_template() -> bytes:
    return TEMPLATE.read_bytes()


def de(value) -> str:
    """Deutsche Schreibweise: 1,333 statt 1.333."""
    return fmt(value).replace(".", ",")


# ----------------------------------------------------------------- Oberflaeche

st.title("Import eduExaminer")

if not TEMPLATE.exists():
    st.error(
        f"Die Strukturvorlage fehlt: `{TEMPLATE}`. Sie liefert den Bauplan für "
        "beide Fragearten und muss neben der App liegen."
    )
    st.stop()

with st.sidebar:
    st.header("Sprache")
    sprache = st.radio(
        "Sprache der Fragen",
        options=["DE", "EN"],
        format_func=lambda k: {"DE": "Deutsch", "EN": "English"}[k],
        horizontal=True,
        label_visibility="collapsed",
    )

    st.header("Bepunktung")

    essay_points = st.number_input(
        "Punkte je offener Frage",
        min_value=0.0, max_value=100.0,
        value=float(DEFAULT_ESSAY_POINTS), step=0.5, format="%.3g",
    )

    st.markdown("**Single Choice** – eine Antwort wählbar:")
    single_points = st.number_input(
        "Punkte für die richtige Antwort",
        min_value=0.0, max_value=100.0,
        value=float(DEFAULT_SINGLE_POINTS), step=0.5, format="%.3g",
    )
    single_wrong = st.number_input(
        "Punkte für falsch angekreuzt (oder leer)",
        min_value=-100.0, max_value=100.0,
        value=float(DEFAULT_SINGLE_WRONG), step=0.5, format="%.3g",
    )
    single_auto = st.checkbox(
        "Fragen mit genau einer richtigen Antwort als Single Choice",
        value=False,
        help="Ohne Haken wird nur Single Choice, was in der Typspalte "
             "'single' stehen hat. Mit Haken zusätzlich jede "
             "'multiple'-Frage, bei der genau eine Antwort richtig ist.",
    )

    st.markdown("**Multiple Choice** – fest eingestellt:")
    st.markdown("Ein Punkt je Antwortmöglichkeit.")
    st.markdown(
        """
| richtig von 4 | richtig | falsch |
|---|---|---|
| 1 | +4 | −1,333 |
| 2 | +2 | −2 |
| 3 | +1,333 | −4 |

| richtig von 6 | richtig | falsch |
|---|---|---|
| 1 | +6 | −1,2 |
| 2 | +3 | −1,5 |
| 3 | +2 | −2 |
| 4 | +1,5 | −3 |
| 5 | +1,2 | −6 |
"""
    )

opts = BuildOptions(
    total=None,   # ein Punkt je Antwortmoeglichkeit
    essay_points=float(essay_points),
    single_points=float(single_points),
    single_wrong=float(single_wrong),
    single_auto=bool(single_auto),
    decimals=DEFAULT_DECIMALS,
    negative=False,
    language=sprache,
)

upload = st.file_uploader(
    "Excel-Datei mit den Fragen",
    type=["xlsx", "xlsm"],
)

if upload is None:
    st.info("Laden Sie eine Excel-Datei hoch.")
    st.stop()

raw = upload.getvalue()

# --- einlesen und prüfen ----------------------------------------------------
try:
    questions, warnings, layout = read_questions(io.BytesIO(raw))
except LayoutError as exc:
    st.error(f"**Aufbau nicht erkannt.** {exc}")
    st.stop()
except AnswerFlagError as exc:
    st.error(f"**Unklarer Wert in einer true/false-Spalte.** {exc}")
    st.stop()
except Exception as exc:  # noqa: BLE001
    st.error(f"**Die Datei konnte nicht gelesen werden.** {type(exc).__name__}: {exc}")
    st.stop()

if not questions:
    st.error("In der Datei wurden keine Fragen gefunden.")
    st.stop()

umgestellt = apply_single_auto(questions, opts)

counts = {}
for q in questions:
    counts[q.qtype] = counts.get(q.qtype, 0) + 1

n_images = sum(len(q.images) for q in questions)

kacheln = [("Fragen gesamt", len(questions)),
           ("Multiple Choice", counts.get("multiple", 0)),
           ("Single Choice", counts.get("single", 0)),
           ("Offene Fragen", counts.get("essay", 0))]
if n_images:
    kacheln.append(("Bilder", n_images))
for spalte, (titel, wert) in zip(st.columns(len(kacheln)), kacheln):
    spalte.metric(titel, wert)

st.caption(f"Erkannter Aufbau: {layout.describe()}")
if layout.header_row:
    st.info(layout.header_note())
if umgestellt:
    st.info(f"{umgestellt} Frage(n) mit genau einer richtigen Antwort "
            f"werden als Single Choice importiert.")

for warning in warnings:
    st.warning(warning)

# --- Vorschau ---------------------------------------------------------------
rows = []
for q in questions:
    pts = points_for(q, opts)
    auswahl = q.qtype in ("multiple", "single")
    rows.append({
        "Nr": q.number,
        "Excel-Zeile": q.row,
        "Art": {"multiple": "Multiple Choice",
                "single": "Single Choice"}.get(q.qtype, "offen"),
        "Antw.": q.n_options or "–",
        "davon richtig": q.n_correct if auswahl else "–",
        "je richtig": de(pts.correct) if auswahl else "–",
        "je falsch": de(pts.wrong) if auswahl else "–",
        "max": de(pts.max_score),
        "Bild": "ja" if q.images else "",
        "Frage": q.text or ("(nur Bild)" if q.images else ""),
    })

with st.expander(f"Vorschau der {len(rows)} Fragen", expanded=False):
    st.dataframe(rows, hide_index=True, use_container_width=True)

if n_images:
    with st.expander(f"{n_images} Bild(er) aus der Datei", expanded=False):
        for q in questions:
            for bild in q.images:
                st.caption(
                    f"Frage {q.number} (Zeile {q.row}) – "
                    f"{bild.width}×{bild.height} px")
                st.image(bild.data, width=min(bild.width or 400, 400))

# --- bauen ------------------------------------------------------------------
try:
    result = convert(io.BytesIO(raw), load_template(), opts)
except BuildError as exc:
    st.error(f"**Umwandlung nicht möglich.** {exc}")
    st.stop()
except Exception as exc:  # noqa: BLE001
    st.error(f"**Unerwarteter Fehler.** {type(exc).__name__}: {exc}")
    st.stop()

out_name = Path(upload.name).with_suffix(".exz").name

sprachname = {"DE": "Deutsch", "EN": "English"}.get(result.language,
                                                    result.language)
st.success(
    f"{len(result.questions)} Fragen umgewandelt, {result.summary()}. "
    f"Sprache: {sprachname}."
)
st.download_button(
    f"⬇  {out_name} herunterladen",
    data=result.exz,
    file_name=out_name,
    mime="application/octet-stream",
    type="primary",
    use_container_width=True,
)

st.markdown(
    """
**In eduExaminer hochladen:** Rolle *Autor* → *Topics Questions* → *import*
→ Reiter **bizExaminer file** → Datei wählen → *Upload*.

Bitte zuerst mit einer einzelnen Frage testen und nach dem Import prüfen,
ob die Punktzahlen stimmen.
"""
)
