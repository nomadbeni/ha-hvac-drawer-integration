# Munkanapló

## 2026-12-20 – Claude Opus 5.5 (Anthropic) – 0.1.0 első változat

**Elkészült:** a teljes integráció a `docs/DISPLAY.md` (`fmt` 1) szerint, tesztekkel, dokumentációval és CI-vel.

**Felépítés**

- `evaluator.py`: a kártya szabályainak átirata (tiszta függvények).
- `packer.py`: a `d`, `v`, `s` csomagolása és a bájtkeret.
- `validation.py`: a `publish` adatainak ellenőrzése; csak ismert mezőt vesz át.
- `pictures.py`: PNG-ellenőrzés, újrakódolás, fájlok (végrehajtó szálon fut).
- `manager.py`: tárolás, élő kiértékelés, entitások élete. Sorrend küldéskor: képek, tárolt leírás, új `rev`, régi képek törlése.
- `image.py`, `websocket.py`, `services.py`, `config_flow.py`: a Home Assistant felületei.

**Értelmezések, ahol a szerződés nem egyértelmű**

- `P` állapota csak `u` vagy `-` (a kártya tesztvektorai szerint), a szövege szám `%` nélkül.
- 1 MB = 1 048 576 bájt, a kártyával egyezően.
- A bájtkeret az attribútumok tömör JSON alakjára vonatkozik, a kártyával azonos képlettel.
- Túl sok élő elem, érintési terület vagy rajz: `too_big`. Nem létező rajz törlése: `not_found`. Nem betöltött integráció: `unknown_command`.
- Ismeretlen mező egy élő elemben: kimarad, nem hiba. Ismeretlen mező a kérés legfelső szintjén: `invalid_format`.
- Üres `v` szöveg: üres lista, a kártya vektorai szerint.
- Futás közben a bájtkeret fölé csak idézőjel és fordított perjel viheti az attribútumokat; ilyenkor a szövegek a JSON-beli hosszuk szerint rövidülnek (`MAX_LIVE_BYTES`).

**Nyitott**

- A bejegyzés írásakor valódi Home Assistanttal, kijelzővel és a HACS ellenőrzőjével még nem futott.

**Döntésre vár**

- A felhasználó nélküli `tap` hívás megengedett, mert az ESPHome így hív. Aki a kijelzőhöz hozzáfér, kapcsolhat.

## 2026-12-20 – Claude Opus 5.5 (Anthropic) – a független ellenőrzés hibáinak javítása

Jelentés: [`docs/reviews/0.1.0-2026-12-20.md`](reviews/0.1.0-2026-12-20.md). A versenyhelyzetek tesztjei: `tests/test_races.py`.

| # | Javítás |
|---|---|
| P2-1 | A küldés és a törlés minden várakozás után, közvetlenül a mentés előtt is megnézi, hogy leáll-e a Home Assistant. Ilyenkor nem ad írást a `Store`-nak, így nem marad halasztott írás; a régi index és a régi képek maradnak. A már megkezdett mentés végigfut. |
| P2-2 | „Lezárva” jelző, amelyet a kirakodás állít be, majd megvárja a zárat. A mentés előtt járó küldés hibát ad, és eltakarít maga után; a már mentett befejeződik, és csak utána rakodik ki az integráció. |
| P2-3 | A README leírja az adatbázis terhelését, és mintát ad a kizárásra (magyarul és angolul). |
| P2-4 | Az integráció méri az attribútumok valódi JSON méretét, és 2410 bájt fölött rövidebbre vágja az idézőjeles, fordított perjeles szövegeket. |
| P3-1 | Új névvel küldéskor az entitások eszközadata is frissül. |
| P3-2 | Ismeretlen rajz képeit az integráció nem törli. A sérült bejegyzés változatlanul az indexben marad, amíg ugyanazzal az azonosítóval újat nem küldenek, vagy nem törlik. |
| P3-3 | Betöltetlen integrációnál az eszköz törlése érthető hibát ad; hiányzó képre 404 a válasz. |
| P3-4 | A szerződés 4. pontja felsorolja a kapcsolható típusokat, mást az integráció `invalid_format` hibával elutasít. A README kimondja, hogy az ESPHome engedélye minden műveletre szól. |
| P3-5 | A hassfest a 2026.11.0 címke commitjára van rögzítve, a HACS művelet megjegyzése pontos. A kártya JavaScript kódjával összevető két teszt a CI-ben kimarad, ezt a munkafolyamat és az `AGENTS.md` is írja. A témacímkék (topics) felvétele a tulajdonos feladata a GitHubon. |
| P3-6 | Ez a bejegyzés, és az előző pontosítása. |
| P3-7 | Teszt a leállásra és a kép újraolvasására. A szövegidőzítő újraértékelése felesleges volt, kikerült. |

## 2026-12-20 – Claude (Anthropic) – `allapot-szin` ág – állapotszín a képen (0.2.0)

Független ellenőrzésre vár. A szerződés mindhárom tárolóban azonos (`docs/DISPLAY.md`, `hvac-display` 2).

- A küldemény három új képet (`tint_dark`, `tint_light`, `tint_mask`) és a `colors` színtáblát hordozhatja. A képeket ugyanaz az ellenőrzés és újrakódolás védi, mint a hátteret, 256 KB korláttal; a színek csak `#rrggbb` alakúak lehetnek.
- `pictures.tint_picture` Pillow-művelettel színez, a végrehajtó szálon; a legutóbbi kép entitásonként a memóriában marad.
- A `p` képverzió az időből készül és mindig nő, újraindítás után is, mert a kijelző a címe alapján ismeri fel a képet.
- A `rev` állapotváltáskor nem változik, így a kijelző érintései érvényesek maradnak.

Ellenőrzés: `ruff`, 423 teszt (a kártya kódjával összevetők is), új: `tests/test_tint.py`. Valódi Home Assistanttal és kijelzővel nem futott.

**Próbakiadás (tulajdonosi jóváhagyással, 2026-12-20):** `v0.2.0-beta.1` erről az ágról, a kártya `v1.7.0-beta.2` próbakiadásával együtt, beolvasztás és független ellenőrzés nélkül. A `manifest.json` verziója `0.2.0`.

## 2026-12-20 – Claude (Anthropic) – `allapot-szin` ág – a független ellenőrzés megjegyzéseinek javítása

- **Képverzió:** a 32 bitre vágott érték miatt a „legalább eggyel nagyobb” védelem sosem érvényesült, ezért visszaállított óránál a verzió ismétlődhetett. Most a teljes szám nő, és csak a kiírás vágja 32 bitre. Ha az óra két indítás között áll vissza, az ismétlődés elvben továbbra is lehetséges.
- **Név:** a vezérlőkarakter helyére szóköz kerül (U-2). Nem elutasítás, mert egy már tárolt rajz különben sérültnek számítana.
- **Gyorsítótár:** egy lassabb válasz már nem szorítja ki az újabb képet.

Ellenőrzés: `ruff`, 426 teszt, a kártya kódjával összevetők is. Nyitott: U-1 (megszakított törlés után maradó fájlok). A `v0.2.0-beta.1` próbakiadás még e javítások nélküli.
