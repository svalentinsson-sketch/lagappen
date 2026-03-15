"""
app.py — Flask-webbapp för lagappen.

Lokalt:  python3 app.py
Render:  gunicorn app:app  (via Procfile)
"""

import re
from datetime import date
from flask import Flask, render_template, request, redirect, url_for, flash
from database import (
    init_db,
    hamta_spelare, lagg_till_spelare, ta_bort_spelare,
    hamta_narvaro, spara_traning,
    hamta_matcher, spara_match,
)

app = Flask(__name__)
app.secret_key = "lagappen-hemlig-nyckel"

# Skapa tabeller vid start (körs en gång; inget händer om de redan finns)
with app.app_context():
    init_db()


# ── Hjälpfunktion ─────────────────────────────────────────────────────────────

def _giltigt_datum(datum: str) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", datum))


# ── Statistik / startsida ─────────────────────────────────────────────────────

@app.route("/")
def index():
    return redirect(url_for("statistik"))


@app.route("/statistik")
def statistik():
    spelare  = hamta_spelare()
    narvaro  = hamta_narvaro()
    matcher  = hamta_matcher()

    antal_traning = len(narvaro)
    antal_matcher = len(matcher)

    stats = []
    for s in spelare:
        namn = s["namn"]
        narvaro_antal = sum(1 for p in narvaro if namn in p["narvarande"])
        mal_antal     = sum(m["mal"].get(namn, 0) for m in matcher)
        procent       = round(narvaro_antal / antal_traning * 100) if antal_traning else 0
        stats.append({
            "namn":            namn,
            "narvaro_antal":   narvaro_antal,
            "narvaro_procent": procent,
            "mal":             mal_antal,
        })

    stats.sort(key=lambda s: (-s["narvaro_procent"], s["namn"].lower()))

    toppskytt = max(stats, key=lambda s: s["mal"], default=None)
    if toppskytt and toppskytt["mal"] == 0:
        toppskytt = None

    return render_template(
        "statistik.html",
        stats=stats,
        antal_traning=antal_traning,
        antal_matcher=antal_matcher,
        toppskytt=toppskytt,
    )


# ── Spelare ───────────────────────────────────────────────────────────────────

@app.route("/spelare")
def spelare():
    return render_template("spelare.html", spelare=hamta_spelare())


@app.route("/spelare/lagg-till", methods=["POST"])
def lagg_till_spelare_route():
    namn      = request.form.get("namn", "").strip()
    fodelsear = request.form.get("fodelseår", "").strip()

    if not namn:
        flash("Ange ett namn.", "fel")
        return redirect(url_for("spelare"))

    if fodelsear not in ("2017", "2018", "2019"):
        flash("Födelseår måste vara 2017, 2018 eller 2019.", "fel")
        return redirect(url_for("spelare"))

    try:
        lagg_till_spelare(namn, int(fodelsear))
        flash(f"{namn} har lagts till!", "ok")
    except ValueError as e:
        flash(str(e), "fel")

    return redirect(url_for("spelare"))


@app.route("/spelare/ta-bort/<namn>", methods=["POST"])
def ta_bort_spelare_route(namn):
    if ta_bort_spelare(namn):
        flash(f"{namn} har tagits bort.", "ok")
    else:
        flash("Spelaren hittades inte.", "fel")
    return redirect(url_for("spelare"))


# ── Närvaro ───────────────────────────────────────────────────────────────────

@app.route("/narvaro")
def narvaro():
    return render_template("narvaro.html", narvaro=hamta_narvaro())


@app.route("/narvaro/ny", methods=["GET", "POST"])
def narvaro_ny():
    spelare = hamta_spelare()

    if request.method == "POST":
        datum = request.form.get("datum", "").strip()
        if not _giltigt_datum(datum):
            flash("Ogiltigt datumformat (ÅÅÅÅ-MM-DD).", "fel")
            return render_template("narvaro_ny.html", spelare=spelare, today=date.today())

        narvarande  = request.form.getlist("narvarande")
        uppdatering = spara_traning(datum, narvarande)

        if uppdatering:
            flash(f"Närvaro för {datum} uppdaterad.", "ok")
        else:
            flash(f"Träning {datum} sparad — {len(narvarande)} av {len(spelare)} var med.", "ok")

        return redirect(url_for("narvaro"))

    return render_template("narvaro_ny.html", spelare=spelare, today=date.today())


# ── Matcher & mål ─────────────────────────────────────────────────────────────

@app.route("/matcher")
def matcher():
    return render_template("matcher.html", matcher=hamta_matcher())


@app.route("/matcher/ny", methods=["GET", "POST"])
def matcher_ny():
    spelare = hamta_spelare()

    if request.method == "POST":
        datum       = request.form.get("datum", "").strip()
        motstandare = request.form.get("motstandare", "").strip()

        if not _giltigt_datum(datum):
            flash("Ogiltigt datumformat (ÅÅÅÅ-MM-DD).", "fel")
            return render_template("matcher_ny.html", spelare=spelare, today=date.today())
        if not motstandare:
            flash("Ange motståndare.", "fel")
            return render_template("matcher_ny.html", spelare=spelare, today=date.today())

        mal = {}
        for s in spelare:
            val = request.form.get(f"mal_{s['namn']}", "0").strip()
            try:
                antal = int(val)
                if antal > 0:
                    mal[s["namn"]] = antal
            except ValueError:
                pass

        spara_match(datum, motstandare, mal)
        flash(f"Match mot {motstandare} sparad — {sum(mal.values())} mål totalt.", "ok")
        return redirect(url_for("matcher"))

    return render_template("matcher_ny.html", spelare=spelare, today=date.today())


# ── Start ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app.run(debug=True, port=5000)
