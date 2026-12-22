# Változások

## Kiadatlan

- **Számérték állítása a kijelzőről (#57):** új `hvac_drawer/number` WS parancs (élő érték, `min`, `max`, `step`, mértékegység, entitásazonosító nélkül) és `hvac_drawer.set_number` művelet (ellenőrzi a `rev`-et, a `kind`-ot, az élő tartományt és a `POLICY_CONTROL` jogot; a szövegként küldött számot is elfogadja). A `taps[].kind` új értéke `number` (`number` / `input_number`), a `d` rekord jelzője `3`.
- **Érintéstípusok jelzése (#57, ellenőrzési javítás K-1):** a `hvac_drawer/info` válasza `tap_kinds` listát ad (`toggle`, `select`, `number`), hogy a kártya ne küldjön olyan érintést, amit az integráció nem ismer.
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
