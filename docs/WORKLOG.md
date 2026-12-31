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

## 2026-12-21 – Claude Opus 5.5 (Anthropic) – `szigoritasok` ág – az #1 és a #2 issue

Független ellenőrzésre vár. A fejlesztést két friss alügynök végezte, a koordináló ügynök átnézte és összefűzte.

**#1, kisebb szigorítások:**

- `services.py`: az `index` csak `int` (a `bool` nem) vagy legfeljebb 3 számjegyből álló ASCII szöveg lehet; tört szám, a `2.0` sem. Az ESPHome szöveget küld, a `data_template` `int`-et.
- `pictures.py`: `optimize=False`, `compress_level=6` (1280×1280 1 bites zajnál 3,3 s helyett 0,2 s, +11% méret; a kimenetnek nincs méretkorlátja, így eddig átmenő kép nem bukik el). Saját `MAX_PIXELS` (1280²) a fejlécből, a Pillow előtt; az `Image.MAX_IMAGE_PIXELS` globális, ezért változatlan.
- Vezérlőkarakter a névben: már a 0.2.0 javította (szóközre cseréli). Új teszt rögzíti, hogy a JSON-méret nem nő.
- U-1: `manager._async_clean_unknown` betöltéskor törli az ismeretlen rajzok képeit, `image` entitásait és eszközeit. Csak ha az index ép (`dict`, `schematics` lista), nincs olvashatatlan azonosítójú sérült bejegyzés, és nincs `.storage/hvac_drawer.corrupt.*` fájl (P3-2-vel összhangban). A bejegyzés betöltése előtt fut, ezért küldéssel nem versenyez.

**#2, CI (csak ennek a tárolónak a része):**

- `validate.yml`: `CARD_REF` = kártya `v1.7.0-beta.2` (784d852…), `TESSERA_REF` = Tessera `main` c209c18 (0.6.0, címke nincs). Új `contract` feladat (`tools/check_contract.py`, bájtra összevet, eltérésnél diff). A `tests` feladat node 24-gyel és `HVAC_CARD_DIR`-rel fut, a kártyás tesztek nem maradnak ki.
- `test_parity.py`: beállított, de használhatatlan `HVAC_CARD_DIR` (nincs `node`, hiányzó forrás) mellett elbukik.
- `requirements_test.txt`: `habluetooth==7.1.2`; a 10.x-szel a tesztcsomag `recover_adapter` cseréje hibát dobott, a CI következő futása is elbukott volna.
- A GitHub témacímkék megvannak.

Ellenőrzés: `ruff`, `tools/check_contract.py` (3× ok), 437 teszt a kártya kódjával összevetőkkel együtt. A munkafolyamat a GitHubon még nem futott (`act` nincs). Valódi Home Assistanttal és kijelzővel nem futott.

**Nyitva:**

- #2 a társ-tárolókban: a kártya CI-jében build, `check.py`, összevetés a társakkal; a Tesseránál ASan tesztek, összevetés, `v0.6.0` címke (utána a `TESSERA_REF` arra írható).
- Döntésre vár: a `friendly_name` nem számít bele a 2400/2410 bájtos keretbe; idézőjelekkel vagy emojikkal teli név JSON-ban hosszabb lehet. A Tessera oldalán kell megnézni, hogy beleszámít-e a 2600 bájtba.
- Megszakadt első küldés után, index nélkül, a két kép a következő ép indexes indulásig marad.

## 2026-12-21 – Claude (Anthropic) – szigoritasok – Közös szerződés és társ-változatok frissítése
**Állapot:** kész; a tulajdonos jóváhagyásával beolvasztásra kerül

- `docs/DISPLAY.md`: a Tessera-plugin 0.6.2 két új pontja bájtra azonosan átvéve (a kártyában és a pluginban ugyanez a szöveg van).
- `validate.yml`: `CARD_REF` = kártya `main` 279c243 (#44, #45 után), `TESSERA_REF` = plugin `main` 0e2b892 (#19, #20 után, 0.6.2). Címke egyikhez sincs; új kiadás a tulajdonos döntése szerint az új funkciók után készül.
- **Ellenőrzés:** `tools/check_contract.py` a két új `main`-nel: 3× ok. A nyitott PR-eket egy külső MI átnézte (blokkoló hiba nélkül; a tulajdonos beillesztette, jelentés a `docs/reviews/`-ba nem készült), a beolvasztást a tulajdonos 2026-12-21-én jóváhagyta.

## 2026-12-22 – Claude Opus 5.5 (Anthropic) – feat-number-picker – Független ellenőrzés (#57) és K-1 javítás
**Állapot:** az ellenőrzés kész (visszaküldve, jelentés a kártya tárolójában: `docs/reviews/kiadatlan-2026-12-22-pr71-57.md`); a K-1 javítás a tulajdonos kérésére elkészült, újabb független ellenőrzésre vár.

- `const.py`: `TAP_KINDS = ("toggle", "select", "number")`; `websocket.py`: a `hvac_drawer/info` válasza `tap_kinds` listát ad; `validation.py` ugyanebből a listából fogad. `tests/test_publish.py` bővítve.
- `docs/DISPLAY.md` a kártyával és a pluginnal bájtra azonos (info mező, 8. pont: régi plugin, frissítési sorrend).
- `validate.yml`: `CARD_REF` = kártya `feat-number-picker` `ec753f9`, `TESSERA_REF` = plugin `feat-number-picker` `2bc2d12`. Beolvasztás után a `main` commitokra kell átírni.
- Pótolva a PR #10 hiányzó CHANGELOG-bejegyzése (K-8).
- Ellenőrzés: `ruff format --check`, `ruff check`, `tools/check_contract.py` (3× ok), 445 teszt.
- Nyitva: K-2 … K-7 (lásd a jelentést).

## 2026-12-22 – Claude Opus 5.5 (Anthropic) – feat-number-picker – K-2 döntés rögzítése
- A tulajdonos döntése: a választó (`select`, `number`) csak alapértelmezett vagy `more-info` `tap_action` esetén jön létre. A `docs/DISPLAY.md` szövege ehhez igazítva, a társ-tárolókkal bájtra azonos.
- `validate.yml`: `CARD_REF` = kártya `feat-number-picker` `4d029c4`, `TESSERA_REF` = plugin `feat-number-picker` `26fd896`. Beolvasztás után a `main` commitokra kell átírni.

## 2026-12-22 – Gemini (Google) – feat-number-picker – Ellenőrzési megjegyzések (K-3–K-8) lezárása (#57)
- `docs/DISPLAY.md`: K-3 pontosítás (`min >= max`/`unknown`/nem szám → `unavailable`, alapértelmezett `0`/`100`/`1`, `unit` ≤ 12 bájt UTF-8, `set_number` hibakódok), bájtra azonos mindhárom tárolóban.
- `validate.yml`: `CARD_REF` és `TESSERA_REF` az új `feat-number-picker` commitokra frissítve.

## 2026-12-22 – Gemini (Google) – main – v0.4.0 kiadás
- Beolvasztva: PR #10 (`519f81f`), független utóellenőrzés (`ha-hvac-drawer/docs/reviews/kiadatlan-2026-12-22-pr71-57-2.md`, elfogadva megjegyzésekkel) és zöld CI után.
- Verziószám: `0.2.0` → `0.4.0` (`manifest.json`, `const.py`, `tests/test_publish.py`, `README.md`, `CHANGELOG.md` 0.3.0 + 0.4.0).
- `validate.yml`: `CARD_REF` = kártya `main` `d52902a` (`v1.8.0`), `TESSERA_REF` = Tessera-plugin `main` `09eed09` (`v0.8.0`).

## 2026-12-31 – Claude (Anthropic) – fix-trendjel-11 – beragadó trendjel (#11)
- A minták mostantól változások (`None` = nem elérhető); az ablak előtti utolsó megmarad, saját időzítő értékeli újra a trendet. Tesztek: `tests/test_trend.py`.
- Egy 10 percnél régebbi, változatlan érték jele `=` (küldés után 10 percig `.`).
- A recorder nélküli tartalék előzmény ugyanezt a mintalistát olvassa; annak hibái (#14, #18) külön PR-ben jönnek.

## 2026-12-31 – Claude (Anthropic) – fix-elozmeny-nevek – előzménylekérés és nevek (#12, #14, #16, #18, #19)
- A lekérés a recorder végrehajtóján fut (attribútumnál `get_significant_states`), a ritkítás `null`-t ad a kimaradásra, a memóriaminták ideje naptári időre számolódik át. Tesztek: `tests/test_history.py` (valódi memóriabeli recorderrel).
- A teszt befagyasztott órája a `loop.time()`-ot is naptári időre állítja, ezért a #18 tesztje valódi órával fut.

## 2026-12-31 – Claude (Anthropic) – fix-fmt2-kind-hatvany – fmt 2, koppintás, hatványalak (#13, #15, #17)
- Javítva a `build_attributes`-ban és a `services.py`-ban; README (hu, en) a `water_heater` hívásával. Tesztek: `tests/test_display_calls.py`.
- A `docs/DISPLAY.md` 3. pontja a toggle területnél csak `homeassistant.toggle`-t ír; a `water_heater` kivételt a közös szerződés következő módosításakor érdemes beleírni.

## 2026-12-31 – Claude (Anthropic) – fix-kozos-szerzodes – közös szerződés, integráció (#20, #21)
- A `docs/DISPLAY.md` és a vektorok a végleges közös másolatok; `evaluator.py` (logikai attribútum), opciók 48 bájt, `decimal`, kerekítés, README. Tesztek: `tests/test_contract.py`.
- Ellentmondás: az `AGENTS.md` szerint a szerződés csak a `fmt` növelésével változhat, a tulajdonos most úgy döntött, hogy visszafelé kompatibilis bővítésnél a `fmt` nem nő. Az `AGENTS.md` nem változott.
- A `CARD_REF` / `TESSERA_REF` a kártya (`a0209f9`) és a Tessera-plugin (`c2738e6`) `main` commitjára átírva (#21); ezekkel 512 teszt és a `check_contract.py` sikeres.

## 2026-12-31 – Claude (Anthropic) – kiadas-0.5.0 – próbakiadás előkészítése
- Verziószám `0.4.0` → `0.5.0` (`manifest.json`, `const.py`, `tests/test_publish.py`, README, CHANGELOG); a `tests/test_select.py` megjegyzése 48 bájt.
- A taget és a Release-t (`v0.5.0-beta.1`) a koordinátor készíti. Élő Home Assistanton és valódi kijelzőn még nincs kipróbálva; a végleges kiadás a tulajdonos próbája után jöhet.
