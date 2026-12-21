# Utasítás MI-ügynököknek

Ez a tároló nyilvános. A [HVAC Drawer kártya `AGENTS.md` fájljának](https://github.com/nomadbeni/ha-hvac-drawer/blob/main/AGENTS.md) szabályai itt is érvényesek: személyes adat és nyomok, MI-jelölés, commit üzenetek, munkamenet, független ellenőrzés, kiadás. Ami itt eltér:

- Ez Home Assistant integráció (Python), nem kártya. Futásidejű függőség nincs, csak az, amit a Home Assistant magával hoz.
- A `docs/DISPLAY.md` közös szerződés a kártyával és a Tessera pluginnal. Változtatni csak mindhárom tárolóban egyszerre, a `fmt` növelésével szabad.
- Az `evaluator.py`, a `packer.py` és a `validation.py` nem importál semmit a Home Assistantból. Az `evaluator.py` a kártya `src/rules.js`, `src/alarms.js` és `src/format.js` fájljának átirata: ha azok változnak, ennek is változnia kell.
- A `tests/fixtures/display-vectors.json` a kártya `test/fixtures/` fájljának változatlan másolata, kézzel nem szerkeszthető.
- Valódi Home Assistanthoz vagy kijelzőhöz teszt nem kapcsolódhat.

Commit előtt:

```bash
python3.14 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
ruff format --check . && ruff check .
HVAC_CARD_DIR=../ha-hvac-drawer pytest -n auto
```

A `HVAC_CARD_DIR` a kártya tárolójának helye: ezzel a tesztek több tízezer véletlen esetet a kártya saját JavaScript kódjával is összevetnek (`node` kell hozzá). Helyben nélküle ez a néhány teszt kimarad; ha be van állítva, de a mappa vagy a `node` hiányzik, elbuknak. A CI a kártya rögzített változatát (`CARD_REF` a `.github/workflows/validate.yml` elején) tölti le, és ezekkel a tesztekkel együtt fut. A közös tesztvektorok mindenhol lefutnak.

A közös szerződés másolatait a `python3 tools/check_contract.py` veti össze a testvértárolókkal (alapból `../ha-hvac-drawer` és `../tessera-hvac-drawer`, vagy `--card`, `--tessera`): a `docs/DISPLAY.md`-nek és a `tests/fixtures/display-vectors.json`-nak bájtra egyeznie kell, eltérésnél kiírja a különbséget. A CI ugyanezt a `CARD_REF` és `TESSERA_REF` változatokkal futtatja. A szerződés vagy a kártya kiértékelésének változásakor a két hivatkozást (teljes commit SHA, mellette a verzió megjegyzésben) ugyanabban a változtatásban kell átírni.
