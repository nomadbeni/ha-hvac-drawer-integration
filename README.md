# HVAC Drawer – Home Assistant integráció

> **Fontos:** ez a tároló **nem önálló termék**, hanem a [HVAC Drawer](https://github.com/nomadbeni/ha-hvac-drawer) kártya kiegészítő része. A fő kártya nélkül nem használható (önmagában nem tartalmaz rajzszerkesztőt és nem jelenít meg folyamatábrát). Teljes képes funkcióleírás: [HVAC Drawer – `docs/FEATURES.md`](https://github.com/nomadbeni/ha-hvac-drawer/blob/main/docs/FEATURES.md).

A [HVAC Drawer](https://github.com/nomadbeni/ha-hvac-drawer) kártyával rajzolt gépészeti folyamatábrákat teszi elérhetővé [Tessera](https://github.com/MaxGramser/homeassistant_espscreen) kijelzőknek. A kártya elküldi a kész háttérképet és az élő elemek leírását, az integráció tárolja ezeket, és folyamatosan kiszámolja az értékeket és állapotokat. A megjelenítést a [Tessera plugin](https://github.com/nomadbeni/tessera-hvac-drawer) végzi.

Ha csak a Home Assistant irányítópultján használod a kártyát, erre az integrációra nincs szükséged.

**Állapot: 0.5.0, próbakiadás (`v0.5.0-beta.1`).** Az automatikus tesztek lefutottak, élő Home Assistanton és valódi kijelzőn még nincs kipróbálva. A hozzá tartozó változatok: HVAC Drawer kártya 1.11.1, Tessera plugin 0.9.0.

## Telepítés

Home Assistant 2026.3 vagy újabb kell hozzá.

1. Nyisd meg a **HACS**-ot, a jobb felső menüben válaszd az **Egyéni tárolók** pontot.
2. Cím: `https://github.com/nomadbeni/ha-hvac-drawer-integration`, típus: **Integration** (Integráció). Add hozzá.
3. Keresd meg a **HVAC Drawer** integrációt a listában, és töltsd le.
4. Indítsd újra a Home Assistantot.
5. **Beállítások → Eszközök és szolgáltatások → Integráció hozzáadása → HVAC Drawer**. Nincs mit beállítani.

HACS nélkül: másold a `custom_components/hvac_drawer` mappát a Home Assistant beállítási mappájának `custom_components` mappájába, majd folytasd a 4. lépéssel.

## Használat

1. A kártya szerkesztőjében küldd el a rajzot a kijelzőre. Ehhez rendszergazdának kell lenned.
2. Megjelenik egy eszköz a rajz nevével és két entitással, például `image.hvac_kazanhaz` (fő, sötét kép) és `image.hvac_kazanhaz_light` (világos kép).
3. A Tessera csempéjénél a fő entitást válaszd ki.

Ha ugyanazzal az azonosítóval újra küldöd a rajzot, az új felülírja a régit, az entitások megmaradnak. Legfeljebb 20 rajz tárolható.

Egy rajz törlése: **Beállítások → Eszközök és szolgáltatások → HVAC Drawer**, a rajz eszközénél **Törlés**. Ezzel a képei és az entitásai is törlődnek.

### Mit mutat a kijelző

- Az állapotok és a riasztások szabályai ugyanazok, mint a kártyán. Elsőbbség: riasztás, nem elérhető, kézi üzem, szabály, alapértelmezett megjelenés.
- A nyugtázás a kártyát megnyitó böngészőé, a kijelző a nyugtázott riasztást is mutatja.
- A szöveges állapotok a Home Assistant belső értékével jelennek meg (`on`, `heat`), lefordítva nem. Ezres tagolás nincs.
- Az állapotjelek fél másodpercen belül frissülnek. Ha csak számok változnak, legfeljebb 5 másodpercenként jut új érték a kijelzőre.
- A 12 bájtnál hosszabb szöveg végére `…` kerül (az ékezetes betű 2, a `°` 2 bájt).

### A `hvac_drawer.tap` művelet

A kijelző ezt hívja, amikor egy érintési területre koppintasz. Adatai: `entity_id` (a fő entitás), `rev` (a megjelenített változat), `index` (a terület sorszáma: egész szám vagy számjegyekből álló szöveg; tört számot, `true`-t, szóközös szöveget elutasít).

- Csak azt az entitást kapcsolja át (`homeassistant.toggle`; `water_heater` esetén az állapot szerint `water_heater.turn_on` vagy `turn_off`), amelyet a rajzban kapcsolhatónak küldtél el. Más entitást nem lehet megadni neki.
- Ha a `rev` nem a most érvényes változaté, nem kapcsol.
- **Ki hívhatja:** a kijelző az ESPHome-on át, felhasználó nélkül hívja, ezért a felhasználó nélküli hívás megengedett (ilyenek az automatizmusok is). Ha felhasználó hívja, csak akkor kapcsol, ha az adott entitást amúgy is vezérelheti. Vagyis **aki hozzáfér a kijelzőhöz, átkapcsolhatja a rajzon kapcsolhatónak jelölt elemeket**: csak olyat jelölj annak, amelynél ez rendben van.
- A `tap` művelettel csak `switch`, `input_boolean`, `light`, `fan`, `valve`, `cover`, `climate`, `water_heater` és `humidifier` entitás kapcsolható. Zárat, riasztóközpontot, szkriptet az integráció nem fogad el. A választókat és a számértékeket lásd lent.
- Az ESPHome-eszköznél engedélyezni kell, hogy Home Assistant műveletet hívjon (az ESPHome integrációban az eszköz beállításai között). **Ez az engedély nem csak a koppintásra szól: az eszköz ezután a Home Assistant bármely műveletét hívhatja.** Csak olyan kijelzőnek add meg, amelynek a programjában megbízol.
- A megerősítő kérdést a kijelző teszi fel, az integráció nem tudja ellenőrizni.

### A `hvac_drawer.select` és a `hvac_drawer.set_number` művelet

A kijelző ezekkel állít üzemmódot és alapjelet. A `tap` művelethez hasonlóan csak a rajzban elküldött területre és a most érvényes `rev`-re működnek, felhasználó nélkül hívhatók, felhasználótól pedig csak akkor, ha az entitást vezérelheti.

| Művelet | Adatok | Entitás | Mit tesz |
|---|---|---|---|
| `hvac_drawer.select` | `entity_id`, `rev`, `index`, `option` | `select`, `input_select` | a megadott opciót választja ki, ha szerepel az entitás élő opciói között |
| `hvac_drawer.set_number` | `entity_id`, `rev`, `index`, `value` | `number`, `input_number` | az értéket beállítja, ha az élő `min` és `max` közé esik |

- **A kártya ezeket a területeket automatikusan elküldi**, ha az elem `tap_action` beállítása az alapértelmezett vagy `more-info`. Vagyis **aki hozzáfér a kijelzőhöz, üzemmódot és alapjelet is állíthat**, akkor is, ha semmit sem jelöltél kapcsolhatónak.
- Kikapcsolás: az elemen `tap_action: none`, majd küldd újra a rajzot.
- A kijelzőn a 48 bájtnál (UTF-8) hosszabb opció nem jelenik meg és nem választható; a megmaradók közül az első 12 látszik.

## Eltávolítás

1. **Beállítások → Eszközök és szolgáltatások → HVAC Drawer → Törlés**. Ez minden rajzot, képet és entitást töröl.
2. A HACS-ban távolítsd el az integrációt, majd indítsd újra a Home Assistantot.

## Adatvédelem és biztonság

- Az integráció nem küld adatot sehová, és nem kér le semmit a hálózatról.
- A képek és a leírás a Home Assistant `.storage` mappájában vannak (`hvac_drawer`, `hvac_drawer_pictures`), nem a nyilvános `www` mappában. A képek csak bejelentkezve vagy a Home Assistant által adott, változó jellel tölthetők le. A `.storage` a Home Assistant biztonsági mentéseibe is bekerül.
- Rajzot küldeni és törölni csak rendszergazda tud. A rajzok listáját (név, entitás, méret) minden bejelentkezett felhasználó lekérheti.
- A fő entitás attribútumaiban a rajzon látható értékek olvashatók annak, aki az entitást láthatja. A felhasznált entitások azonosítója nem szerepel bennük. Az attribútumok nem kerülnek az előzményekbe, de minden frissítés új sort ír az adatbázisba (lásd lent).
- Csak PNG kép fogadható el, egyenként legfeljebb 1 MiB. Az integráció ellenőrzi, majd újrakódolja, így a fájlban lévő egyéb adat nem marad meg.

### Az adatbázis kímélése

A fő entitás minden frissítése új sor a felvevő (`recorder`) adatbázisának `states` táblájában, akkor is, ha az attribútumok nem kerülnek bele. Folyamatosan változó számoknál ez rajzonként **naponta legfeljebb 17 280 sor**; ha az állapotjelek is gyakran váltanak, több. Az entitások előzményeire nincs szükség, ezért érdemes kizárni őket a `configuration.yaml` fájlban, majd újraindítani a Home Assistantot:

```yaml
recorder:
  exclude:
    entity_globs:
      - image.hvac_*
```

Ha már van `recorder:` rész a fájlban, abba illeszd be. Ha átnevezted a rajz entitásait, a saját neveiket írd ide. A minta minden `image.hvac_` kezdetű entitásra vonatkozik.

## Hibaelhárítás

| Jelenség | Teendő |
|---|---|
| A kártya szerint az integráció nincs telepítve | A letöltés után újra kell indítani a Home Assistantot, és az integrációt hozzá is kell adni. |
| `too_big` hiba | Túl sok az élő elem, vagy túl nagy a kép. Küldj kevesebb élő elemet, vagy oszd ketté a rajzot. |
| Koppintásra nem kapcsol | Engedélyezd az ESPHome-eszköznek a műveletek hívását. Ha a rajzot közben újraküldted, várd meg, amíg a kijelző frissül. |

## MI-jelölés

A tárolóban minden kódot és leírást teljes egészében mesterséges intelligencia (Claude, Anthropic) készít; minden kiadás előtt egy másik, független MI ellenőrzi.

## Felelősség és licenc

Nem hivatalos termék. Nem áll kapcsolatban a Home Assistant / Open Home Foundation, az ESPHome vagy a Tessera projekttel, sem épületautomatizálási gyártóval. Megjelenítésre és egyszerű kapcsolásra való, biztonsági feladatra nem használható. Licenc: MIT, lásd [`LICENSE`](LICENSE).

---

## English

> **Important:** this repository is **not a standalone product**; it is a companion component of the [HVAC Drawer](https://github.com/nomadbeni/ha-hvac-drawer) card and cannot be used without it. Full visual feature guide (Hungarian): [`docs/FEATURES.md`](https://github.com/nomadbeni/ha-hvac-drawer/blob/main/docs/FEATURES.md).

Home Assistant integration that makes schematics drawn with the [HVAC Drawer](https://github.com/nomadbeni/ha-hvac-drawer) card available to [Tessera](https://github.com/MaxGramser/homeassistant_espscreen) displays. The card sends a finished background picture and the description of the live elements; the integration stores them and keeps calculating the values and states. The [Tessera plugin](https://github.com/nomadbeni/tessera-hvac-drawer) shows them. You do not need this integration to use the card in a dashboard.

**Status: 0.5.0, beta (`v0.5.0-beta.1`).** The automated tests pass; it has not been tried with a real Home Assistant installation or display yet. Matching versions: HVAC Drawer card 1.11.1, Tessera plugin 0.9.0.

**Installation** (Home Assistant 2026.3 or newer): in HACS open *Custom repositories*, add `https://github.com/nomadbeni/ha-hvac-drawer-integration` with type *Integration*, download it, restart Home Assistant, then add **HVAC Drawer** under *Settings → Devices & services*. There is nothing to configure.

**Use:** send the schematic from the card's editor (administrators only), then choose the main entity, for example `image.hvac_kazanhaz`, in the Tessera tile. Delete a schematic on its device page. Deleting the integration deletes every schematic, picture and entity.

**Who may call `hvac_drawer.tap`:** the display calls it through ESPHome, which has no user, so calls without a user are allowed. A user's call works only if that user may control the entity. The action toggles only entities that were published as tappable (a `water_heater` gets `turn_on` or `turn_off` according to its state), and only if the `rev` matches the live version. This means that **anyone with access to the display can toggle those elements**. The `index` must be a whole number or a text of digits. The `tap` action works only on `switch`, `input_boolean`, `light`, `fan`, `valve`, `cover`, `climate`, `water_heater` and `humidifier` entities. The ESPHome device must be allowed to perform Home Assistant actions; **that permission is not limited to taps, the device can then call any Home Assistant action**, so give it only to a display whose firmware you trust.

**Modes and setpoints:** `hvac_drawer.select` (`entity_id`, `rev`, `index`, `option`; `select` / `input_select`) picks an option that the entity offers right now, and `hvac_drawer.set_number` (`entity_id`, `rev`, `index`, `value`; `number` / `input_number`) sets a value within its live `min` and `max`. The same rules on users and `rev` apply as for `tap`. **The card sends these areas automatically** when the element's `tap_action` is the default or `more-info`, so **anyone with access to the display can also change modes and setpoints**, even if you marked nothing as tappable. To turn this off, set `tap_action: none` on the element and send the schematic again. Options longer than 48 bytes (UTF-8) cannot be chosen on the display; the first 12 of the rest are shown.

**Database:** every update of the main entity adds a row to the recorder's `states` table, although the attributes are not recorded. With constantly changing numbers this is **up to 17,280 rows a day per schematic**, more if state marks also change often. The history of these entities is not needed, so exclude them in `configuration.yaml` and restart Home Assistant (merge it into an existing `recorder:` section, and use your own names if you renamed the entities):

```yaml
recorder:
  exclude:
    entity_globs:
      - image.hvac_*
```

**Privacy:** nothing is sent to or fetched from the network. Pictures and descriptions are stored in Home Assistant's private `.storage` folder, which is also part of its backups. Only administrators can publish or remove; every signed-in user can list the schematics. The live attributes contain the values shown on the schematic but no entity ids, and they are not recorded in the history.

**AI notice:** all code and documentation in this repository are created entirely by AI (Claude, Anthropic); another, independent AI reviews them before each release.

Unofficial project, not affiliated with Home Assistant / the Open Home Foundation, ESPHome, Tessera or any building automation vendor. Not for safety functions. MIT licence.
