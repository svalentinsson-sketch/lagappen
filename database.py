"""
database.py — PostgreSQL-databaslager för lagappen.

Anslutning sker via miljövariabeln DATABASE_URL, som Render sätter
automatiskt när du kopplar en PostgreSQL-databas till din tjänst.

Lokalt: sätt DATABASE_URL i terminalen innan du startar appen:
  export DATABASE_URL="postgresql://localhost/lagappen"
"""

import os
import psycopg2
import psycopg2.extras
import psycopg2.errors


def _conn() -> psycopg2.extensions.connection:
    """
    Öppna en anslutning mot PostgreSQL.
    RealDictCursor gör att rader returneras som vanliga Python-dict.

    Render sätter DATABASE_URL med schemat postgres:// (äldre format).
    psycopg2 kräver postgresql://, så vi konverterar vid behov.
    """
    url = os.environ.get("DATABASE_URL", "")
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return psycopg2.connect(url, cursor_factory=psycopg2.extras.RealDictCursor)


def init_db() -> None:
    """Skapa tabeller om de inte redan finns. Anropas en gång vid appstart."""
    conn = _conn()
    try:
        with conn:                          # commit vid framgång, rollback vid fel
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS spelare (
                        id        SERIAL PRIMARY KEY,
                        namn      TEXT    NOT NULL UNIQUE,
                        fodelsear INTEGER NOT NULL
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS traning (
                        id    SERIAL PRIMARY KEY,
                        datum TEXT   NOT NULL UNIQUE
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS narvaro (
                        traning_id   INTEGER NOT NULL
                                     REFERENCES traning(id) ON DELETE CASCADE,
                        spelare_namn TEXT NOT NULL
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS match (
                        id          SERIAL PRIMARY KEY,
                        datum       TEXT NOT NULL,
                        motstandare TEXT NOT NULL
                    )
                """)
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS match_mal (
                        match_id     INTEGER NOT NULL
                                     REFERENCES match(id) ON DELETE CASCADE,
                        spelare_namn TEXT    NOT NULL,
                        antal        INTEGER NOT NULL DEFAULT 0
                    )
                """)
    finally:
        conn.close()


# ── Spelare ───────────────────────────────────────────────────────────────────

def hamta_spelare() -> list[dict]:
    conn = _conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT namn, fodelsear FROM spelare ORDER BY LOWER(namn)"
                )
                return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def lagg_till_spelare(namn: str, fodelsear: int) -> None:
    """Kastar ValueError om spelaren redan finns."""
    conn = _conn()
    try:
        with conn:
            with conn.cursor() as cur:
                try:
                    cur.execute(
                        "INSERT INTO spelare (namn, fodelsear) VALUES (%s, %s)",
                        (namn, fodelsear),
                    )
                except psycopg2.errors.UniqueViolation:
                    raise ValueError(f"'{namn}' finns redan i laget.")
    finally:
        conn.close()


def ta_bort_spelare(namn: str) -> bool:
    """Returnerar True om spelaren hittades och togs bort."""
    conn = _conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM spelare WHERE namn = %s", (namn,))
                return cur.rowcount > 0
    finally:
        conn.close()


# ── Närvaro ───────────────────────────────────────────────────────────────────

def hamta_narvaro() -> list[dict]:
    """
    Returnerar träningspassen sorterade med senaste först.
    Format: [{'datum': str, 'narvarande': [str, ...]}, ...]
    """
    conn = _conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, datum FROM traning ORDER BY datum DESC")
                traning_rader = cur.fetchall()

                resultat = []
                for t in traning_rader:
                    cur.execute(
                        "SELECT spelare_namn FROM narvaro WHERE traning_id = %s",
                        (t["id"],),
                    )
                    narvarande = [r["spelare_namn"] for r in cur.fetchall()]
                    resultat.append({"datum": t["datum"], "narvarande": narvarande})

        return resultat
    finally:
        conn.close()


def spara_traning(datum: str, narvarande: list[str]) -> bool:
    """
    Sparar ett träningspass. Skriver över om datumet redan finns.
    Returnerar True om det var en uppdatering (datumet fanns).
    """
    conn = _conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM traning WHERE datum = %s", (datum,)
                )
                befintlig = cur.fetchone()

                if befintlig:
                    traning_id  = befintlig["id"]
                    cur.execute(
                        "DELETE FROM narvaro WHERE traning_id = %s", (traning_id,)
                    )
                    uppdatering = True
                else:
                    # RETURNING id ersätter SQLites lastrowid
                    cur.execute(
                        "INSERT INTO traning (datum) VALUES (%s) RETURNING id",
                        (datum,),
                    )
                    traning_id  = cur.fetchone()["id"]
                    uppdatering = False

                if narvarande:
                    psycopg2.extras.execute_values(
                        cur,
                        "INSERT INTO narvaro (traning_id, spelare_namn) VALUES %s",
                        [(traning_id, namn) for namn in narvarande],
                    )

        return uppdatering
    finally:
        conn.close()


# ── Matcher & mål ─────────────────────────────────────────────────────────────

def hamta_matcher() -> list[dict]:
    """
    Returnerar matcher sorterade med senaste först.
    Format: [{'datum': str, 'motstandare': str, 'mal': {namn: antal}}, ...]
    """
    conn = _conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, datum, motstandare FROM match ORDER BY datum DESC"
                )
                match_rader = cur.fetchall()

                resultat = []
                for m in match_rader:
                    cur.execute(
                        "SELECT spelare_namn, antal FROM match_mal WHERE match_id = %s",
                        (m["id"],),
                    )
                    mal = {r["spelare_namn"]: r["antal"] for r in cur.fetchall()}
                    resultat.append({
                        "datum":       m["datum"],
                        "motstandare": m["motstandare"],
                        "mal":         mal,
                    })

        return resultat
    finally:
        conn.close()


def spara_match(datum: str, motstandare: str, mal: dict[str, int]) -> None:
    """Sparar en ny match med mål per spelare."""
    conn = _conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO match (datum, motstandare) VALUES (%s, %s) RETURNING id",
                    (datum, motstandare),
                )
                match_id = cur.fetchone()["id"]

                if mal:
                    psycopg2.extras.execute_values(
                        cur,
                        "INSERT INTO match_mal (match_id, spelare_namn, antal) VALUES %s",
                        [(match_id, namn, antal) for namn, antal in mal.items()],
                    )
    finally:
        conn.close()
