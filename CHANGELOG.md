# Változások

## 0.5.0 (próbakiadás: `v0.5.0-beta.1`)

Próbakiadás: élő Home Assistanton és valódi kijelzőn még nincs kipróbálva. Társai: `ha-hvac-drawer` 1.11.1, `tessera-hvac-drawer` 0.9.0.

- **Logikai attribútum a feltételben (kártya #85):** az igaz attribútum a `"true"` és az `"on"`, a hamis a `"false"` és az `"off"` értékkel is egyezik, ugyanúgy, mint a kártyán. Emiatt egy `state_not: "on"` feltétel igaz attribútumnál már nem teljesül (`state_not: "off"` hamisnál sem).
- **Hosszú opciók (Tessera-plugin #34):** a 48 bájtnál hosszabb opció kimarad a választóból (eddig 63 volt, de a kijelző levágta és nem lehetett kiválasztani); a `current` ilyenkor üres.
- **Tizedesjel és tizedesek (Tessera-plugin #40):** az előzmény- és a számérték-válasz `decimal` mezőt ad; `precision` nélkül az előzmény annyi tizedesre kerekít, amennyi az értékekhez kell (1–6).
- **README (#20):** a `select` és a `set_number` művelet, az automatikus küldés és a kikapcsolása, magyarul és angolul.
- **Közös szerződés (#21):** a `docs/DISPLAY.md`, a tesztvektorok és a CI rögzített társ-változatai frissítve.
- **Színezés nélküli `fmt` 2 rajz (#13):** a kijelző `fmt: 1`-et kap, így a plugin megjeleníti.
- **Koppintás (#15):** a `water_heater` az állapota szerint `turn_on` / `turn_off` hívást kap; a `tap` művelet `select` és `number` területre `unknown_tap` hibát ad.
- **Számérték (#17):** a `set_number` a hatványalakú értéket (`1e7`, `1e-5`) is elfogadja.
- **Trend-ablak üres idővödre (#14 kiegészítése):** az üres vödör az utolsó mért értéket tartja, nem az előző vödör átlagát.
- **Trend-ablak attribútumon (#12):** a csak attribútumot érintő változások is bekerülnek a görbébe.
- **Adatkimaradás (#14):** a nem elérhető szakasz `null`, vagyis szakadás a görbén, nem az utolsó érték ismétlése.
- **Előzménylekérés (#16):** az olvasás és a feldolgozás a recorder saját végrehajtóján fut, az adatbázishiba a naplóba kerül.
- **Recorder nélkül (#18):** a tartalék görbe a memóriában tárolt minták valódi időpontjait követi.
- **Nevek (#19):** a trend-ablak és a választók neve 24 bájtig megmarad.
- **A trendjel nem ragad be (#11):** a 10 perces ablak elején érvényes érték megmarad kiinduló értéknek, nem elérhető vagy nem számértékű állapotnál a jel `.`, és a jel az idő múlásával is frissül, állapotváltozás nélkül.

## 0.4.0

- **Számérték állítása a kijelzőről (#57):** új `hvac_drawer/number` WS parancs (élő érték, `min`, `max`, `step`, mértékegység, entitásazonosító nélkül) és `hvac_drawer.set_number` művelet (ellenőrzi a `rev`-et, a `kind`-ot, az élő tartományt és a `POLICY_CONTROL` jogot; a szövegként küldött számot is elfogadja). A `taps[].kind` új értéke `number` (`number` / `input_number`), a `d` rekord jelzője `3`.
- **Érintéstípusok jelzése (#57, ellenőrzési javítás K-1):** a `hvac_drawer/info` válasza `tap_kinds` listát ad (`toggle`, `select`, `number`), hogy a kártya ne küldjön olyan érintést, amit az integráció nem ismer.
- Közös szerződés (`docs/DISPLAY.md`): összehangolva a `tessera-hvac-drawer` `v0.8.0` és a `ha-hvac-drawer` `v1.8.0` kiadásokkal (`CARD_REF` / `TESSERA_REF` a kiadási `main` commitokra rögzítve).

## 0.3.0

- **Közös formátum `hvac-display` 3:** elemnév (`tn`), trendjel (`t`), riasztáslista (`an`/`a`), UTF-8 névvágás és `after_dependencies: ["recorder"]`.
- **Trend előzmény WS (`hvac_drawer/history`):** `[start_ts, end_ts]` alapú 60 vödrös mintavételezés forward-fill-lel, 2800 B válaszkorlát, a szenzor `entity_id`-ja nem kerül ki a kijelzőnek.
- **`select` / `input_select` (#52):** `hvac_drawer/options` WS (63 B/opció, max. 12 opció, 2800 B korlát) és `hvac_drawer.select` szolgáltatás (`rev`, `kind`, élő opciólista és jogosultság ellenőrzése), magyar/angol fordításokkal.
- A `hvac_drawer.tap` művelet `index` mezője csak egész számot vagy számjegyekből álló szöveget fogad el; a `true`, a tört szám és a szóközös szöveg hibát ad, nem kapcsol át egy másik elemet.
- A képek újrakódolása kiszámíthatóbb ideig tart: nagy, zajos képnél is gyors, cserébe a tárolt kép kissé (legfeljebb kb. 10%-kal) nagyobb lehet.
- 1280×1280 képpontnál nagyobb képet az integráció már a kibontás előtt elutasít.
- Induláskor az integráció törli a megszakadt küldés vagy törlés után maradt képeket, entitásokat és eszközöket, de csak ép indexnél, és nem akkor, ha a Home Assistant sérült indexet tett félre.
- A `docs/DISPLAY.md` két új pontja a Tessera-plugin 0.6.2-ből (türelmi idő a hiányzó képnél, sarokjelvény a régi vagy hiányzó képnél); az integráció működése nem változott. A CI rögzített társ-változatai: kártya `main` 279c243 (#45 után), Tessera-plugin `main` 0e2b892 (0.6.2).
- Fejlesztői: a CI a kártya rögzített változatával (v1.7.0-beta.2) is lefuttatja az összevető teszteket, és elbukik, ha a `docs/DISPLAY.md` vagy a közös tesztvektorok eltérnek a kártya és a Tessera plugin rögzített másolatától (`tools/check_contract.py`). A tesztfüggőségek közé bekerült a `habluetooth==7.1.2`, mert a frissebb változattal a tesztek el sem indultak.

## 0.2.0

- **A gépek az állapotuk színét veszik fel a kijelző képén** (pl. járó szivattyú, égő láng), a kártyával azonos szabály szerint. Állapotváltáskor az integráció új képet készít, két kép között legalább 3 másodperccel; az állapotjel addig is friss.
- Adatformátum: `hvac-display` 2 (`docs/DISPLAY.md`), új attribútum: `p`, a kép verziója. A színezés nélküli, régebbi küldemények (`fmt` 1) és a már tárolt rajzok változatlanul működnek.
- A képverzió visszaállított óránál sem ismétlődik futás közben; a rajz nevében a vezérlőkarakter helyére szóköz kerül.
- A színezéshez a kártya újabb változata és a Tessera-plugin 0.6.0 kell, és a rajzot újra kell küldeni.

## 0.1.0

Első változat.

- A HVAC Drawer kártyából küldött rajzok (sötét és világos háttérkép, élő elemek, érintési területek) tárolása.
- Rajzonként két `image` entitás; a fő entitás attribútumai hordozzák az élő értékeket a Tessera pluginnak (`hvac-display` 1, lásd `docs/DISPLAY.md`).
- Az állapotok kiértékelése a kártyával azonos szabályokkal.
- `hvac_drawer/info`, `hvac_drawer/publish`, `hvac_drawer/remove` websocket parancs.
- `hvac_drawer.tap` művelet a kijelző érintéseihez, csak kapcsolható entitástípusokra.
- Magyar és angol fordítás.
