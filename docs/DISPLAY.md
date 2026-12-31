# Kijelzőre küldés: közös adatformátum (`hvac-display` 3)

> **Állapot: tulajdonos által jóváhagyva (2026-12-21).** Az előző változat a `hvac-display` 2. Utolsó módosítás: 2026-12-31 (logikai attribútum, 48 bájtos opció, riasztásnevek mérete, `decimal` a válaszokban).

Három rész beszél egymással: a **kártya** (képet és leírást készít), az **integráció** (`hvac_drawer`, tárol, értékel és előzményt ad), és a **Tessera plugin** (megjelenít). Ez a fájl a közös szerződés; mindhárom tárolóban ugyanaz a szöveg áll. Változtatni csak mindhárom helyen egyszerre, a `fmt` növelésével lehet. A `fmt` nem nő, ha a bővítés visszafelé kompatibilis: új, elhagyható mező, amelyet a régi fél figyelmen kívül hagy, és amelynek hiánya a korábbi viselkedést jelenti.

## 1. Elv

- A kártya a rajzból **kész háttérképet** készít (csövek, gépek, rögzített feliratok), és mellé a **színezést**: a gépek mely képpontjai és mennyire veszik fel az állapot színét.
- Az állapot színét az integráció teszi a képre, a kártyával azonos szabály szerint; szám, jel és felirat nem kerül a képre.
- Az integráció Home Assistantban tárolja a képet és a leírást, kiszámolja az értékeket, az állapotokat és a trendjeleket, és egy `image` entitás attribútumaiban adja tovább.
- A plugin a képet 1:1 méretben jelzi ki, és fölé rajzolja az élő elemeket. Entitásazonosítót nem kap, szabályt nem értékel.
- Mozgó áramlás nincs. Az áramlást álló nyíl mutatja, amely csak áramláskor látszik.
- **Újdonság (`fmt` 3, #42 és tulajdonosi kérés 2026-12-21):**
  1. **Elemnév** a `T` (érintés) megerősítő kérdésében (`tn`).
  2. **Trendjel** (`↑` / `↓`) a `V` értékek mellett (`t`).
  3. **Koppintásra nyíló trend-ablak** a `V` értékeken a `hvac_drawer/history` websocket paranccsal (a Tessera nyilvános Plugin API 0.32 nem engedi a beépített trend nézet közvetlen megnyitását, de `tessera::send()` + `ha_commands` támogatott).
  4. **Riasztáslista** az `A` harangnál (`an` küldéskor rögzített nevek + `a` aktív sorszámok).

## 2. Kártya / plugin → integráció (websocket)

Szolgáltatás helyett websocket parancs, mert a szolgáltatáshívás adata (a kép is) eseményként végigmenne a rendszeren.

### `hvac_drawer/info` (bármely bejelentkezett felhasználó)
Válasz: `{ "version": "0.3.0", "fmt": 3, "max_slots": 120, "tap_kinds": ["toggle", "select", "number"], "schematics": [{ "slug", "name", "entity_id", "width", "height", "rev" }] }`.
Az `fmt` az integráció legmagasabb ismert formátuma. A kártya `fmt: 3`-as integrációval 3-asként küld; régebbi (`fmt: 2` / `1`) integrációval 2-esként küld, és figyelmeztet, hogy a `fmt` 3-as adatok (`tn`, `t`, trend-ablak, `an`/`a`) kimaradnak.
A `tap_kinds` az integráció által elfogadott érintéstípusok listája (`taps[].kind`, #57). A kártya csak ezeket küldi; a többit figyelmeztetéssel kihagyja. Ha a mező hiányzik, az integráció régebbi: `fmt` 3 esetén `["toggle", "select"]`, régebbi `fmt` esetén `["toggle"]` értendő.
Ha a parancs ismeretlen (`unknown_command`), az integráció nincs telepítve: a kártya ezt érthetően kiírja.

### `hvac_drawer/publish` (csak rendszergazda)

| Mező | Típus | Korlát |
|---|---|---|
| `fmt` | szám | `3` (`1` és `2`: régi küldemény, az integráció visszafelé kompatibilisen elfogadja) |
| `slug` | `[a-z0-9_]` | 1–24 karakter; ugyanaz a `slug` felülírja a korábbit |
| `name` | szöveg | 1–60 karakter |
| `width`, `height` | egész | 200–1280, a kép pontos mérete |
| `decimal` | `","` vagy `"."` | tizedesjel |
| `png_dark`, `png_light` | base64 PNG | egyenként legfeljebb 1 MB kibontva, pontosan `width`×`height` |
| `colors`, `tint_dark`, `tint_light`, `tint_mask` | lásd „Színezés” | mind a négy, vagy egyik sem |
| `slots` | lista | legfeljebb 120, lásd 3. |
| `taps` | lista | legfeljebb 40, lásd 4. |

Válasz: `{ "entity_id", "rev", "bytes", "max_bytes" }`. Hiba: szabványos websocket hiba, `code`: `invalid_format` | `too_big` | `bad_picture` | `unauthorized`, a `message` megnevezi az elemet és a mezőt.

#### Színezés

| Mező | Tartalom |
|---|---|
| `tint_mask` | base64 PNG, `width`×`height`. Piros csatorna: mennyire látszik az állapotszín (0–255). Zöld csatorna: az elemhez tartozó `M` sorszáma a `slots` listában **+ 1**; 0: nincs színezés. Kék: 0. |
| `tint_dark`, `tint_light` | base64 PNG, `width`×`height`: a kép fekete állapotszínnel; ahol a maszk 0, fekete. |
| `colors` | `{ "dark": { jel: "#rrggbb" }, "light": { … } }`: az `s` jeleinek színe a felhasználó témájából, `-` nélkül. |

A három PNG egyenként legfeljebb 256 KB, átlátszóság nélkül. Egy színezett képpont csatornánként: `min(255, tint + ⌊maszk × szín / 255⌋)`. `-` állapotnál (nincs megjelenés) a `png_dark` / `png_light` képpontja marad, amely az elem saját színeivel készül.

A gép színe az `M` elem állapotát követi, **a kézi üzem figyelmen kívül hagyásával** (a kártyán a kézi üzem csak jel, nem színezi át a gépet). A kártya elhagyja a színezést (és a gépeket semleges színnel rajzolja), ha nincs változó állapotú elem, vagy a színezés nem férne a korlátokba.

### `hvac_drawer/remove` (csak rendszergazda)
`{ "slug" }`: törli a rajzot, a képeket és az entitásokat.

### `hvac_drawer/history` (új, `fmt` 3 — bármely bejelentkezett felhasználó; a plugin `ha_commands`-ban engedélyezve)
A Tessera plugin `tessera::send()` hívással kéri le egy `V` érték előzménysorát, **entitásazonosító átadása nélkül**.

Kérés (≤ 512 bájt):
```json
{ "type": "hvac_drawer/history", "entity_id": "image.hvac_kazankor", "rev": "a1b2c3d4", "slot": 3, "hours": 24 }
```
- `hours`: `1` | `24` | `168` (1 óra / 24 óra / 7 nap).
- `slot`: a `slots` lista 0-tól induló sorszáma; csak `k: "V"` és `entity`-vel rendelkező elemre érvényes.
- Korlátozás: slotonként legfeljebb 1 kérés / 2 másodperc (`too_often`).

Válasz (a Tessera ~3 KB-os `on_message` korlátján belül):
```json
{ "ok": true, "hours": 24, "min": 42.1, "max": 68.4, "unit": "°C", "decimal": ",", "name": "Puffer felső", "p": [42.1, 43.0, 44.5, null, 46.0] }
```
- `p`: legfeljebb **60** tömörített adatpont, időben egyenletesen ritkított vödrök átlaga, a `min` és a `max` mértékegységében; hiányzó adat: `null`. Az integráció kiszámítja, hogy a válasz UTF-8 mérete biztosan **≤ 2800 bájt** legyen.
- `min`, `max`, `p`: JSON-számok, az elem `precision` értéke szerint kerekítve. `precision` nélkül a kerekítés az értékekhez igazodik: legalább 1, legfeljebb 6 tizedes, ezen belül annyi, hogy a nagyobb abszolút értékű szélsőérték három értékes jegye és a `min` és a `max` különbsége is megmaradjon (`42.1`–`68.4`; `1.512`–`1.514`; `0.042`–`0.049`).
- `decimal` (opcionális): a rajz tizedesjele, `","` vagy `"."`, a `publish` `decimal` mezője szerint. Ha hiányzik vagy más, pont.
- Hiba válasz / websocket hiba: `not_found` | `stale_rev` | `not_trend` | `no_history` | `too_often`.

## 3. Élő elemek (`slots`)

Koordináta: a kép képpontja, bal felső sarok a 0,0; egész, 0–1280. A sorrend az elem sorszáma.

| `k` | Mi | Helyzet | Adatforrás |
|---|---|---|---|
| `V` | érték szövegként | `x`, `y`: a szövegdoboz bal felső sarka, `w`: szélessége, `size`: 0 kicsi, 1 közepes, 2 nagy, `align`: `l`/`c`/`r`, `trend?`: `true`/`false` | `entity`, `attribute?`, `precision?`, `prefix?`, `suffix?`, `rules?` |
| `M` | állapotjel | `x`, `y`: a jel közepe | `entity?`, `rules?`, `manual?`, `alarm?` (a kártya `symbols[]` mezői, normalizálva) |
| `P` | szelepállás-sáv | `x`, `y`: bal felső sarok, `w` | `entity`, `position` `{attribute?, min, max}` |
| `F` | áramlásnyíl | `x`, `y`: közép, `dir`: `n`/`e`/`s`/`w` | `entity` (a cső `flow` mezője) |
| `A` | harang | `x`, `y`: közép | `entities`, `alarm_when?`, `alarm_unavailable?`, `names?` (legfeljebb 12 név, sorrendben az `entities`-hez igazítva, egyenként ≤ 24 bájt UTF-8) |

`rules` = a kártya `state_rules` listája; a kiértékelés szabályai a kártya `src/rules.js`, `src/alarms.js` és `src/format.js` fájljával **azonosak**. Ezt közös tesztvektorok őrzik (`display-vectors.json`, a kártya kódja állítja elő).

**Logikai attribútum a feltételben** (`rules[].when`, `alarm_when`; `state` és `state_not`, listában is): az igaz (`true`) attribútum a `"true"` és az `"on"`, a hamis (`false`) a `"false"` és az `"off"` értékkel is egyezik. Ez csak a valódi logikai értékre igaz: a `"true"` szöveg vagy az `1` szám továbbra is csak önmagával egyezik. A nagybetű számít. A logikai érték nem szám, ezért `above` / `below` nem teljesül rá.

### `trend` mező (`V` elemnél)
- Opcionális logikai érték (`fmt` 3). A kártya bekapcsolhatja automatikusan, ha a feliraton `labels[].sparkline` aktív, illetve a szerkesztőben külön is kapcsolható.
- Az integráció a saját állapotelőzményéből számolja az utolsó **10 perc** változását: a küszöb `10^(-precision)` (pl. `precision: 1` → `0.1`; `precision: 0` → `1`; nincs `precision` → `0.1`). Ha nincs korábbi érték vagy nem számértékű: `.`.

### `names` mező (`A` elemnél)
- Opcionális szöveglista (legfeljebb 12 elem az első 12 riasztó entitáshoz), egyenként legfeljebb **24 bájt UTF-8**, vezérlőkarakter, `|` és `;` nélkül.
- A kártya a küldéskor rögzíti a szimbólum/harang `name` vagy az entitás `friendly_name` értékéből (ezzel a korábbi `friendly_name`-kérdés lezárult). A nevek **statikusak**: futás közben csak az aktív riasztások sorszámai mennek át az `a` attribútumban.

## 4. Érintés (`taps`)

`{ "x", "y", "w", "h", "entity", "confirm", "kind?", "name?" }`: téglalap, amelyre koppintva az integráció átkapcsolja az entitást (`kind: "toggle"`, alapértelmezett), opcióválasztó ablakot nyit (`kind: "select"`, #52) vagy számérték-állító ablakot nyit (`kind: "number"`, #57).
- **`toggle`:** csak olyan elem kerülhet ide, amelynek a kártyán kifejezetten `toggle` a `tap_action`-je. Megengedett entitástípusok: `switch`, `input_boolean`, `light`, `fan`, `valve`, `cover`, `climate`, `water_heater`, `humidifier`; `confirm`: a kijelző rákérdez. Az integráció `homeassistant.toggle`-t hív, a `water_heater` kivételével: annak nincs `toggle` művelete, ezért `off` állapotban `water_heater.turn_on`, minden más állapotban `water_heater.turn_off` hívást kap.
- **`select`:** megengedett entitástípusok: `select`, `input_select` (a kártya alapértelmezett vagy `more-info` `tap_action` esetén automatikusan exportálja; más `tap_action`, pl. `none`, `toggle`, `navigate` mellett nem lesz érintési terület). A `d` rekordban a `confirm` jelző helyén `"2"` áll. A plugin koppintásra a `hvac_drawer/options` WS paranccsal lekéri az aktuális opciólistát (`{ "ok": true, "name", "current", "options" }`, hiba: `not_found` | `stale_rev` | `not_select`), a kiválasztott opciót pedig szó szerint, `hvac_drawer.select` művelettel küldi (az integráció ellenőrzi a `rev`-et és hogy az opció szerepel-e az élő `options` listában).
  - **Opciók korlátja:** egy opció legfeljebb **48 bájt UTF-8**, mert a Tessera a válasz szövegeit ennyinél levágja, és a levágott szöveg nem választható ki. Az integráció a hosszabb opciót **kihagyja** (nem rövidíti), és a megmaradók közül az első 12-t adja, az eredeti sorrendben. A kihagyott opció a kijelzőről nem választható.
  - `current`: az élő állapot; ha 48 bájtnál hosszabb, üres szöveg. A plugin a `current`-tel egyező opciót emeli ki; ha nincs ilyen, egyiket sem.
- **`number`:** megengedett entitástípusok: `number`, `input_number` (a kártya alapértelmezett vagy `more-info` `tap_action` esetén automatikusan exportálja; más `tap_action`, pl. `none`, `toggle`, `navigate` mellett nem lesz érintési terület). A `d` rekordban a `confirm` jelző helyén `"3"` áll. A plugin koppintásra a `hvac_drawer/number` WS paranccsal lekéri az aktuális értéket és a tartományt (`{ "ok": true, "name", "current", "min", "max", "step", "unit", "decimal" }`, hiba: `not_found` | `stale_rev` | `not_number` | `unavailable`; az `unknown`, nem szám állapot és a `min >= max` tartomány is `unavailable`, hiányzó `min`/`max`/`step` esetén az alapérték `0` / `100` / `1`, a `unit` legfeljebb 12 bájt UTF-8; a `decimal` opcionális, jelentése a `hvac_drawer/history` válaszéval azonos), a beállított értéket pedig `hvac_drawer.set_number` művelettel küldi `{ "entity_id", "rev", "index", "value" }`, ahol a `value` a `decimal`-tól függetlenül mindig ponttal írt szám (az integráció ellenőrzi a `rev`-et, az élő `min`–`max` tartományt és a jogosultságot, majd `number.set_value` / `input_number.set_value` szolgáltatást hív; hiba: `not_loaded` | `unknown_schematic` | `old_version` | `unknown_tap` | `entity_unavailable` | `out_of_range`).
- Legkisebb méret 48×48 képpont. Mást (pl. zár, riasztóközpont, szkript) a kártya figyelmeztetéssel kihagy, az integráció `invalid_format` hibával elutasít.

- **`name` (opcionális, `fmt` 3):** rövid elemnév, legfeljebb **24 bájt UTF-8**, vezérlőkarakter és `|` nélkül. A kártya a szimbólum `name` mezőjéből, ennek hiányában az entitás `friendly_name`-jéből tölti; a szerkesztőben felülírható. A Tessera `TapPopup` kérdése: „`<name>`: bekapcsolod?” (üres `name` esetén az eddigi általános kérdés).

## 5. Integráció → plugin (entitásattribútumok)

Rajzonként két `image` entitás: a fő (sötét kép) hordozza az attribútumokat, a másik csak a világos képet. Az entitás állapota a HA szerinti (a kép időpontja).

| Attribútum | Tartalom |
|---|---|
| `fmt` | `3`, ha a rajz `fmt` 3-ként lett küldve (`2`, ha színezett régi; `1`, ha színezés nélküli régi) |
| `rev` | 8 hexa karakter: a képek és a leírás lenyomata |
| `p` | csak `fmt` ≥ 2-nél (ha van színezés): a kép verziója, 8 hexa karakter. Minden átszínezéskor új, soha nem ismétlődik |
| `n` | `slots` száma |
| `alt` | a világos kép entitásazonosítója (48 bájt fölött üres) |
| `d` | a leírás (lásd lent), 48 karakteres ASCII darabokban |
| `v` | a szövegek `\|` jellel összefűzve, legfeljebb 48 **bájtos** darabokban, UTF-8 karaktert nem vág ketté; a szövegben lévő `\|` és vezérlőkarakter szóköz lesz |
| `s` | elemenként egy állapotkarakter, 48-as darabokban |
| `t` | *(új, `fmt` 3, opcionális)* elemenként egy trendkarakter (`+` nő, `-` csökken, `=` áll, `.` nincs adat / nem kért), 48-as darabokban |
| `tn` | *(új, `fmt` 3, opcionális)* a `T` elemek rövid nevei `\|` jellel összefűzve, legfeljebb 48 **bájtos** UTF-8 darabokban (0-tól a `T` sorszáma szerint; üresen elmarad) |
| `an` | *(új, `fmt` 3, opcionális)* az `A` harangok előre rögzített riasztásnevei `\|` jellel összefűzve, harangonként `;` elválasztóval, legfeljebb 48 **bájtos** UTF-8 darabokban (a nevekben `\|`, `;` és vezérlőkarakter szóköz lesz) |
| `a` | *(új, `fmt` 3, opcionális)* az `A` harangok aktív riasztó sorszámai (0-based, base36 `0`–`b` karakterek, harangonként `\|` jellel elválasztva), 48 karakteres ASCII darabokban |

### Bájtkeret (2400 / 2410 / 2600 bájt) és elhagyási sorrend

A Tessera a listák elemeit 48 bájtnál, az egészet **2600 bájtnál** vágja. Az integráció publikáláskor a legrosszabb esetre számol (minden `V` 12 bájt `v`-ben, az összes `tn`, `t`, `an`, `a` max. mérettel — `a`-nál minden harang minden neve aktívnak számítva), és **2400 bájt** fölött `too_big` hibával elutasít. Futás közben a 12 bájtnál hosszabb `v` szöveget rövidíti (`…`).

A plugin **minden** `an` és `a` listát elfogad, amely a 2400 bájtos keretbe belefér. A keretből következő legnagyobb méret (csak harangokból álló rajz, darabolás és JSON nélkül számolva): `an` **1979 bájt** (7 harang, 80 név), `a` **791 bájt** (61 harang), a kettő együtt legfeljebb **2065 bájt**. Ezt a közös tesztvektorok `alarm_lists` része rögzíti.

**Legrosszabb eset áttekintés (pl. 120 elem, 10 `T`, 2 `A` × 6 név):**
- `d` (120 elem): +1 karakter/`V` (pl. 30 `V` → +30 B).
- `t` (120 elem): ~120 B + JSON keret (~132 B).
- `tn` (10 × max 24 B): legfeljebb ~260 B.
- `an`: harangonként 12 × max 24 B, elválasztókkal és JSON kerettel ~325 B; a példában (2 × 6 név) összesen is ennyi, 2 × 12 névnél ~645 B.
- `a`: nevenként és harangonként 1 B; a példában (12 aktív) ~22 B.

Ha a teljes csomag meghaladja a **2400 bájtot**, a kártya a küldéskor figyelmeztetéssel ebben a **kötött sorrendben** hagyja el az opcionális `fmt` 3 bővítményeket:
1. Először az **`an`** és **`a`** (riasztásnevek — a harang és a koppintásra nyíló ablak a darabszámot továbbra is mutatja).
2. Másodszor a **`t`** (trendjelek — a koppintós trend-ablak a `hvac_drawer/history` parancson át ettől még működik).
3. Utoljára a **`tn`** (érintésnevek — a biztonságos kapcsoláshoz ez a legfontosabb).

### `d` nyelvtana

Elválasztó nélküli, rögzített szélességű rekordok. `NN` = kétjegyű, kisbetűs base36 szám (0–1295).

```
d      = ("1" | "2") W:NN H:NN { rekord }
rekord = "V" x:NN y:NN w:NN size:0|1|2 align:l|c|r [trend:0|1]
       | "M" x:NN y:NN
       | "P" x:NN y:NN w:NN
       | "F" x:NN y:NN dir:n|e|s|w
       | "A" x:NN y:NN
       | "T" x:NN y:NN w:NN h:NN confirm:0|1|2|3  (a lista végén; 2 = select opcióválasztó, 3 = number értékállító)
```

- Verziójegy: `"1"` = régi `fmt` 1/2 (nincs `trend` karakter a `V`-ben); `"2"` = `fmt` 3 (a `V` rekord végén mindig ott a `trend:0|1` karakter).
- A `T` nem számít bele az `n`-be; a `T` rekordok saját, 0-tól induló sorszáma az érintés indexe. Ismeretlen betű vagy verziójegy: a plugin hibát ír ki (`pic_unknown_fmt`), nem találgat.

### `s` karakterei

| Jel | Jelentés | Jel | Jelentés |
|---|---|---|---|
| `-` | nincs megjelenés | `h` | fűt |
| `r` | jár / áramlik | `c` | hűt |
| `x` | áll / nem áramlik | `d` | leolvaszt |
| `f` | hiba, riasztás | `i` | készenlét |
| `w` | figyelmeztetés | `0` | kikapcsolva |
| `m` | kézi üzem | `o` | nyitva |
| `u` | nem elérhető | `z` | zárva |

Elsőbbség: riasztás > nem elérhető > kézi üzem > szabály > alapértelmezett megjelenés. A `v` szövege: `V` a formázott érték, `P` egész százalék, `A` az aktív riasztások száma, `M` és `F` üres.

Színezett képen (`fmt` ≥ 2 és van érvényes `p`, #55) a rutin állapotok (`r`, `x`, `0`, `h`, `c`, `d`, `i`, `o`, `z`) külön `M` jele elmarad, mert az ikon színe mutatja az állapotot (tulajdonosi kérés, kivétel az „állapotot nem csak szín jelezze” szabály alól). A kézi üzem (`m`), a hiba (`f`), a figyelmeztetés (`w`) és a nem elérhető (`u`) `M` jele színezett képen is megjelenik.

## 6. Frissítés

- Állapotjel-változás: összevonva, legfeljebb 0,5 s késéssel. Csak számérték vagy trendjel változása: legfeljebb 5 másodpercenként.
- Átszínezett kép: a változással együtt, de két kép között legalább 3 másodperc telik el; színezett képen az `m`/`f`/`w`/`u` jel addig is azonnal mutatja a friss állapotot (a rutin `r`/`x`/`0`… váltás a következő átszínezett képpel látszik).
- Az attribútumok nem kerülnek a HA előzményeibe (`_unrecorded_attributes`).
- Új `rev` csak akkor jelenik meg, amikor a képek már tárolva vannak.

## 7. Plugin

- Kép címe: `/api/image_proxy/<entity_id>?v=<p>`, `fmt` 1-nél `?v=<rev>` (világos megjelenésnél az `alt` entitásé).
- Ha csak a `p` változik, a régi kép az új megérkezéséig kint marad. Új `rev` esetén a régi kép azonnal eltűnik.
- Ha az új címre a Tessera azt feleli, hogy nincs kép, a plugin 10 másodpercig még betöltést jelez (a Tessera magától újra kérdez), és csak utána írja ki, hogy a kép nem érkezett meg.
- Ha a kint maradt régi kép 10 másodperc után sem cserélődött az új `p` szerintire, vagy a kép nem érkezett meg, a plugin a csempe jobb felső sarkában kis, üreges jelvényt rajzol (régi kép: kör óramutatókkal; nincs kép: négyzet áthúzott képpel), és a régi képnél ezt alul ki is írja. A 10 másodpercen belül megérkező kép nem villant jelvényt. Az élő értékek közben is frissek; a plugin a kapcsolat megszakadását nem látja, mert a Tessera erről nem szól a pluginnak.
- A csempe üresen (nincs entitás) kiírja a **pontos belső méretét**: ezt kell a kártya küldésablakában megadni. Ha a kép mérete eltér, a plugin a kép tényleges keretéhez igazítja az élő elemeket, és jelzi, hogy újra kell küldeni.
- Ha `d`, `v`, `s` (vagy megadott `t`) darabszáma nem egyezik `n`-nel, hibát ír ki.
- **Trendjel (`t`):** a `V` érték mellett `↑` (`+`) vagy `↓` (`-`); ha a betűkészlet nem tartalmazza a jelet (`ui::covers`), tartalékként `^` / `v`.
- **Trend-ablak (`V`, `trend:1`):** koppintásra (ha nem fed át `T` területtel; a `T` mindig elsőbbséget élvez) a plugin saját `Popup`/`Card`-ot nyit `1ó` / `24ó` / `7n` gombokkal, és `tessera::send()`-del meghívja a `hvac_drawer/history` parancsot. A válaszból LVGL grafikon (vonal + min/max felirat) készül.
- **Számok az ablakokban:** a tizedesjel a válasz `decimal` mezője (ha hiányzik vagy más, pont). A tizedesek száma az értékhez igazodik: a trend-ablak a `min`-t és a `max`-ot azonos számú, mégpedig a legkevesebb olyan tizedessel (0–6) írja, amellyel mindkettő a kapott értéket adja (`0.042` és `0.049` → „0,042” és „0,049”; `42.1` és `68` → „42,1” és „68,0”). Az értékállító ablak a `step`, illetve a rácson kívüli érték tizedeseit mutatja. Egyszeres pontosságra kerekített JSON-számból (pl. `0.1`) nem lehet látható vagy elküldött kerekítési maradék (`0.100000001`).
- **Koppintás `T` területre:** `hvac_drawer.tap` művelet `{ "entity_id", "rev", "index" }` adattal. Az integráció eltérő `rev` esetén nem kapcsol. `confirm: 1` esetén a kérdésben szerepel a `tn` szerinti elemnév, ha meg van adva.
- **Riasztáslista (`A`):** koppintásra a plugin felugró ablakban listázza az `a` sorszámaihoz tartozó `an` neveket. Ha a harangnak van aktív riasztása, de egy nevet sem lehet kiírni (nincs `an`/`a`, a harangnak nincs neve, vagy csak a 12. utáni entitások riasztanak), az ablak a `v` szerinti darabszámot mutatja. A lista csak az első 12 entitás nevét ismeri, ezért a harang száma ennél nagyobb lehet. Aktív riasztás nélkül nem nyílik ablak.
- Ahol nincs kép (`ui::pictures()` hamis) vagy nem jön meg, a plugin ezt kiírja, és az élő elemeket kép nélkül is mutatja.

## 8. Visszafelé kompatibilitás

- Az **integráció** elfogad `fmt` 1, 2 és 3 küldeményt.
- A **3-as plugin** kirajzolja az `fmt` 1, 2 és 3 entitásokat (hiányzó `t`/`tn`/`an`/`a` esetén a `fmt` 2 viselkedést mutatja).
- A **régi plugin** `fmt` 3 entitásnál érthető üzenetet mutat (`pic_unknown_fmt`), nem omlik össze.
- A **kártya** régebbi (`fmt` 2) integrációval `fmt` 2-ként küld, és figyelmeztet a kimaradó `fmt` 3 funkciókra.
- A **kártya** a `hvac_drawer/info` `tap_kinds` listájában nem szereplő érintéstípust (pl. `number` a #57 előtti integrációnál) kihagyja, és figyelmeztet; a küldés többi része nem változik.
- A **régi plugin** a `decimal` mezőt figyelmen kívül hagyja, és pontot ír. A **régi integráció** válaszában nincs `decimal`: az új plugin is pontot ír.
- A **régi integráció** 49–63 bájtos opciót is adhat; ez a kijelzőn levágva jelenik meg, és kiválasztva `invalid_option` hibát ad. A javításhoz az integrációt kell frissíteni, a plugin régi változata is jó hozzá.
- A **régi plugin** 511 bájtnál hosszabb `an` vagy 63 bájtnál hosszabb `a` esetén egyik harang listáját sem nyitja meg; a rajz többi része működik.
- **Logikai attribútum:** a kártya a `true` / `false` feltételt eddig is `"on"` / `"off"` szövegként küldte, ezért a tárolt rajzot nem kell újraküldeni. Amíg csak az egyik fél frissült, az ilyen feltétel a kártyán és a kijelzőn eltérhet.
- A **régi plugin** a `T` rekord ismeretlen jelzőjét (`2` a #52 előtt, `3` a #57 előtt) hibás mezőnek veszi, és a rajz helyén hibaüzenetet mutat. Frissítési sorrend új érintéstípusnál: előbb a Tessera-plugin, utána az integráció, végül a kártya.

## 9. Közös tesztvektorok (`display-vectors.json`)

A kártya kódja állítja elő (`tools/display_vectors.mjs`), az integráció bájtra azonos másolatot tart (`tests/fixtures/display-vectors.json`), kézzel egyik sem szerkeszthető. Minden entitás kitalált.

| Rész | Tartalom |
|---|---|
| `eval` | egy elem szövege, `v` szerinti alakja és állapotkaraktere, a logikai attribútumra írt feltételekkel együtt |
| `tint` | a színezés egy színcsatornája |
| `pack_d`, `pack_v`, `pack_s` | a `d` (`"1"` fejléccel), a `v` és az `s` darabolása |
| `alarm_lists` | az `an` és az `a` darabolása és a teljes csomag legrosszabb mérete `fmt` 3-ban, köztük a 2400 bájtos keretbe még éppen beleférő leghosszabb `an` és `a` |

A `t`, a `tn`, a `"2"` fejlécű `d` és az elhagyási sorrend vektorai még nincsenek meg; ezeket a tárolók saját tesztjei ellenőrzik.

## 10. Biztonság

- A PNG (a színezésé is) fejléc- és méretellenőrzés után újrakódolva kerül a HA saját tárolójába (nem a `www` mappába). SVG nem fogadható el.
- A `publish` csak a felhasználó gombnyomására fut. A `tap` csak a publikált `taps` entitásait kapcsolhatja.
- A `history` parancs csak a publikált `image` entitás és aktuális `rev` `V` slotjaira ad ki tömörített adatot; entitásazonosítót soha nem ad ki a kijelzőnek.
- Legfeljebb 20 rajz.
