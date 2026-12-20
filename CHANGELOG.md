# Változások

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
