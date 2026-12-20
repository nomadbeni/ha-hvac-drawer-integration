# Kijelzőre küldés: közös adatformátum (`hvac-display` 1)

Három rész beszél egymással: a **kártya** (képet és leírást készít), az **integráció** (`hvac_drawer`, tárol és értékel), és a **Tessera plugin** (megjelenít). Ez a fájl a közös szerződés; mindhárom tárolóban ugyanaz a szöveg áll. Változtatni csak mindhárom helyen egyszerre, a `fmt` növelésével lehet.

## 1. Elv

- A kártya a rajzból **kész háttérképet** készít (csövek, gépek semleges állapotban, rögzített feliratok). Semmi élő nincs a képen.
- Az integráció Home Assistantban tárolja a képet és a leírást, kiszámolja az értékeket és állapotokat, és egy `image` entitás attribútumaiban adja tovább.
- A plugin a képet 1:1 méretben jelzi ki, és fölé rajzolja az élő elemeket. Entitásazonosítót nem kap, szabályt nem értékel.
- Mozgó áramlás nincs. Az áramlást álló nyíl mutatja, amely csak áramláskor látszik.

## 2. Kártya → integráció (websocket)

Szolgáltatás helyett websocket parancs, mert a szolgáltatáshívás adata (a kép is) eseményként végigmenne a rendszeren.

### `hvac_drawer/info` (bármely bejelentkezett felhasználó)
Válasz: `{ "version": "0.1.0", "fmt": 1, "max_slots": 120, "schematics": [{ "slug", "name", "entity_id", "width", "height", "rev" }] }`.
Ha a parancs ismeretlen (`unknown_command`), az integráció nincs telepítve: a kártya ezt érthetően kiírja.

### `hvac_drawer/publish` (csak rendszergazda)

| Mező | Típus | Korlát |
|---|---|---|
| `fmt` | szám | 1 |
| `slug` | `[a-z0-9_]` | 1–24 karakter; ugyanaz a `slug` felülírja a korábbit |
| `name` | szöveg | 1–60 karakter |
| `width`, `height` | egész | 200–1280, a kép pontos mérete |
| `decimal` | `","` vagy `"."` | tizedesjel |
| `png_dark`, `png_light` | base64 PNG | egyenként legfeljebb 1 MB kibontva, pontosan `width`×`height` |
| `slots` | lista | legfeljebb 120, lásd 3. |
| `taps` | lista | legfeljebb 40, lásd 4. |

Válasz: `{ "entity_id", "rev", "bytes", "max_bytes" }`. Hiba: szabványos websocket hiba, `code`: `invalid_format` | `too_big` | `bad_picture` | `unauthorized`, a `message` megnevezi az elemet és a mezőt.

### `hvac_drawer/remove` (csak rendszergazda)
`{ "slug" }`: törli a rajzot, a képeket és az entitásokat.

## 3. Élő elemek (`slots`)

Koordináta: a kép képpontja, bal felső sarok a 0,0; egész, 0–1280. A sorrend az elem sorszáma.

| `k` | Mi | Helyzet | Adatforrás |
|---|---|---|---|
| `V` | érték szövegként | `x`, `y`: a szövegdoboz bal felső sarka, `w`: szélessége, `size`: 0 kicsi, 1 közepes, 2 nagy, `align`: `l`/`c`/`r` | `entity`, `attribute?`, `precision?`, `prefix?`, `suffix?`, `rules?` |
| `M` | állapotjel | `x`, `y`: a jel közepe | `entity?`, `rules?`, `manual?`, `alarm?` (a kártya `symbols[]` mezői, normalizálva) |
| `P` | szelepállás-sáv | `x`, `y`: bal felső sarok, `w` | `entity`, `position` `{attribute?, min, max}` |
| `F` | áramlásnyíl | `x`, `y`: közép, `dir`: `n`/`e`/`s`/`w` | `entity` (a cső `flow` mezője) |
| `A` | harang | `x`, `y`: közép | `entities`, `alarm_when?`, `alarm_unavailable?` |

`rules` = a kártya `state_rules` listája; a kiértékelés szabályai a kártya `src/rules.js`, `src/alarms.js` és `src/format.js` fájljával **azonosak**. Ezt közös tesztvektorok őrzik (`display-vectors.json`, a kártya kódja állítja elő).

## 4. Érintés (`taps`)

`{ "x", "y", "w", "h", "entity", "confirm" }`: téglalap, amelyre koppintva az integráció **csak** `homeassistant.toggle`-t hív az adott entitásra. Csak olyan elem kerülhet ide, amelynek a kártyán kifejezetten `toggle` a `tap_action`-je. Legkisebb méret 48×48 képpont. Megengedett entitástípusok: `switch`, `input_boolean`, `light`, `fan`, `valve`, `cover`, `climate`, `water_heater`, `humidifier`; mást (pl. zár, riasztóközpont, szkript) a kártya figyelmeztetéssel kihagy, az integráció `invalid_format` hibával elutasít. `confirm`: a kijelző rákérdez.

## 5. Integráció → plugin (entitásattribútumok)

Rajzonként két `image` entitás: a fő (sötét kép) hordozza az attribútumokat, a másik csak a világos képet. Az entitás állapota a HA szerinti (a kép időpontja).

| Attribútum | Tartalom |
|---|---|
| `fmt` | `1` |
| `rev` | 8 hexa karakter: a képek és a leírás lenyomata |
| `n` | `slots` száma |
| `alt` | a világos kép entitásazonosítója (48 bájt fölött üres) |
| `d` | a leírás (lásd lent), 48 karakteres ASCII darabokban |
| `v` | a szövegek `\|` jellel összefűzve, legfeljebb 48 **bájtos** darabokban, UTF-8 karaktert nem vág ketté; a szövegben lévő `\|` és vezérlőkarakter szóköz lesz |
| `s` | elemenként egy állapotkarakter, 48-as darabokban |

A Tessera a listák elemeit 48 bájtnál, az egészet 2600 bájtnál vágja. Az integráció ezért publikáláskor a legrosszabb esetre számol (minden `V` 12 bájt), és **2400 bájt** fölött `too_big` hibával elutasít. Futás közben 12 bájtnál hosszabb szöveget rövidít (`…`).

### `d` nyelvtana

Elválasztó nélküli, rögzített szélességű rekordok. `NN` = kétjegyű, kisbetűs base36 szám (0–1295).

```
d      = "1" W:NN H:NN { rekord }
rekord = "V" x:NN y:NN w:NN size:0|1|2 align:l|c|r
       | "M" x:NN y:NN
       | "P" x:NN y:NN w:NN
       | "F" x:NN y:NN dir:n|e|s|w
       | "A" x:NN y:NN
       | "T" x:NN y:NN w:NN h:NN confirm:0|1      (a lista végén)
```

A `T` nem számít bele az `n`-be; a `T` rekordok saját, 0-tól induló sorszáma az érintés indexe. Ismeretlen betű: a plugin hibát ír ki, nem találgat.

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

## 6. Frissítés

- Állapotjel-változás: összevonva, legfeljebb 0,5 s késéssel. Csak számérték változása: legfeljebb 5 másodpercenként.
- Az attribútumok nem kerülnek a HA előzményeibe (`_unrecorded_attributes`).
- Új `rev` csak akkor jelenik meg, amikor a képek már tárolva vannak.

## 7. Plugin

- Kép címe: `/api/image_proxy/<entity_id>?v=<rev>` (világos megjelenésnél az `alt` entitásé).
- A csempe üresen (nincs entitás) kiírja a **pontos belső méretét**: ezt kell a kártya küldésablakában megadni. Ha a kép mérete eltér, a plugin a kép tényleges keretéhez igazítja az élő elemeket, és jelzi, hogy újra kell küldeni.
- Ha `d`, `v`, `s` darabszáma nem egyezik `n`-nel, hibát ír ki.
- Koppintás `T` területre: `hvac_drawer.tap` művelet `{ "entity_id", "rev", "index" }` adattal. Az integráció eltérő `rev` esetén nem kapcsol.
- Ahol nincs kép (`ui::pictures()` hamis) vagy nem jön meg, a plugin ezt kiírja, és az élő elemeket kép nélkül is mutatja.

## 8. Biztonság

- A PNG fejléc- és méretellenőrzés után újrakódolva kerül a HA saját tárolójába (nem a `www` mappába). SVG nem fogadható el.
- A `publish` csak a felhasználó gombnyomására fut. A `tap` csak a publikált `taps` entitásait kapcsolhatja.
- Legfeljebb 20 rajz.
