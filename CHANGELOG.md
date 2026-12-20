# Változások

## 0.1.0

Első változat.

- A HVAC Drawer kártyából küldött rajzok (sötét és világos háttérkép, élő elemek, érintési területek) tárolása.
- Rajzonként két `image` entitás; a fő entitás attribútumai hordozzák az élő értékeket a Tessera pluginnak (`hvac-display` 1, lásd `docs/DISPLAY.md`).
- Az állapotok kiértékelése a kártyával azonos szabályokkal.
- `hvac_drawer/info`, `hvac_drawer/publish`, `hvac_drawer/remove` websocket parancs.
- `hvac_drawer.tap` művelet a kijelző érintéseihez, csak kapcsolható entitástípusokra.
- Magyar és angol fordítás.
