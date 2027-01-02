# Górska diorama: spacer w pierwszej osobie

Relaksacyjny spacer po dioramie skalnego labiryntu, w przeglądarce na komputerze i telefonie.
Scena powstaje w Blenderze ze skryptów, a chodzi się po niej w three.js.

![Porównanie ze zdjęciem](wynik/porownanie-ze-zdjeciem.jpg)

## Szybki start

```bash
cd web
npm install
npm run dev
```

Gotowy, skompresowany model jest w repozytorium (`web/public/model/diorama.glb`), więc Blender
nie jest potrzebny do samego spaceru. Po dopisaniu `?debug` do adresu widać licznik FPS i pozycję.

| Polecenie | Co robi |
|---|---|
| `blender/build.sh` | buduje całą scenę od zera, wypala światło i renderuje podglądy do `wynik/`; `DIORAMA_WYNIK=build/proba blender/build.sh` robi to samo na próbę w osobnym folderze, a `DIORAMA_WYPALANIE=1x12` (partie x próbki) szybko wypala światło zgrubne |
| `npm run optimize-model` | kompresuje `wynik/diorama.glb` (58 MB) do `web/public/model/` (6,4 MB razem z obrazkiem `dno.webp`) |
| `npm run pack-ground` | pakuje skany gruntu z `wejscie/tekstury/` do `web/public/model/ziemia/` (1,9 MB, a dla telefonu 0,5 MB) |
| `npm run paint-room` | maluje rozmyty pokój widoczny nad ramą: `web/public/model/pokoj.webp` (5 kB) |
| `npm run check-walk` | sprawdza bez przeglądarki, że do każdego punktu da się dojść |
| `npm run build`, `npm run preview` | wersja produkcyjna i jej podgląd pod `localhost:4173` |
| `npm run compare-light -- teraz` | zdjęcia światła z siedmiu stałych miejsc do `wynik/swiatlo/` |
| `npm run screenshots` | test i zrzuty z komputera oraz telefonu (przy działającym `preview`, wymaga Chrome) |

Publiczny link do testów na telefonie, przy działającym `preview`:

```bash
cloudflared tunnel --url http://localhost:4173 --protocol http2
```

Jeśli adres cloudflared się nie otwiera, zadziała localtunnel. Strona poprosi o hasło, którym jest
publiczny adres IP tego komputera (pokazuje go https://loca.lt/mytunnelpassword).

```bash
npx localtunnel --port 4173
```

## Struktura

```
wejscie/                materiał źródłowy (nie zmieniać)
blender/
  config.py             wymiary, przebieg kładki i ścieżek
  rocks_data.py         obrysy skał odczytane ze zdjęcia
  common.py             szum, próbkowanie, budowa siatek, materiały
  textures.py           wypala tekstury do PNG
  terrain.py            grunt z mapy wysokości: siatka rzadka i gęsta
  floor.py              dno przejść: spłaszczenia, woda, błoto, półki, rynienki, koleiny, ślady butów, kępy żwiru i mchu
  rocks.py              bryły skał
  boardwalk.py          kładka, platformy, schody, barierki
  frame.py              dębowa rama: głęboka skrzynka 3 x 9 cm z uciosami
  trees.py              drzewa i kamienie
  plants.py             runo: 28 modeli paproci, traw, borówki, szczawika, płonnika, siewek i grzybów (miejsca: wejscie/runo-plan.csv)
  debris.py             luźne drobiazgi: kamyki, odłamki, patyki, szyszki, korzenie
  litter.py             modele patyków (16) i szyszek (10)
  drips.py              krawędzie okapów, z których kapie woda
  bake.py               wypala światło nieba i odbite do wierzchołków skał, gruntu i ramy
  scene.py              składa wszystko, eksportuje .blend i .glb
  render.py             rendery i porównanie ze zdjęciem
web/src/
  main.ts               pętla klatek i stany: start, spacer, czytanie, pauza
  world.ts              wczytanie modelu, niebo, światło, mgła
  light.ts, mood.json   pochmurne światło i odczyt światła wypalonego w Blenderze
  rock.ts               powierzchnia skał i gruntu: faktura, wilgoć, glony, mech, kałuże
  frame.ts              rama: słoje dębu, mech przy ziemi, podziałka ołówkiem
  reflections.ts        odbicie skał w najważniejszej kałuży (tylko komputer)
  life.ts               krople, nartniki, muszki, opadające igły i liście
  rings.ts              kręgi na wodzie, które wyginają odbicie
  collision.ts          pytania do siatki kolizji (BVH)
  player.ts             fizyka chodzenia
  input.ts              mysz, klawiatura, dotyk
  triggers.ts           wyzwalacze
  viewpoints.ts         treść i położenie punktów widokowych
  markers.ts, ui.ts     znaczniki w świecie i nakładka HTML
wynik/                  rendery i zrzuty
```

## Etap 1: scena w Blenderze

Skala: 1 cm dioramy = 1 m. Mapa ma oś Y w dół, Blender w górę, a three.js ma w górę oś Y zamiast Z.
Wszystkie zamiany są w jednym miejscu (`to_blender` w `config.py`, `at` w `viewpoints.ts`).

- **Grunt** to siatka punktów co 0,75 m, podniesionych na wysokość z `heightfield.npy`. Mapa jest
  wygładzona i szczeliny są w niej płytkie, więc między skałami grunt jest obniżony. W przejściach
  punkty leżą co 15 cm. Obie siatki mają na styku te same punkty, więc nie ma między nimi szpar.
- **Dno przejść** (`floor.py`) ma płaskie odcinki z krótkimi progami, wydeptany środek, piasek usypany
  u stóp ścian i niskie półki skalne. Wody nie rozkładamy ręcznie: program zalewa zagłębienia
  i zostawia ją tam, skąd nie ma odpływu. Głębokość wody i błoto trafiają do obrazka `dno`, który czyta shader.
  Siatka co 15 cm jest za rzadka na koleiny i ślady butów, więc te kształty są w obrazkach `formy` i `slady`.
- **Skały** to osobne bryły. Obrys pochodzi ze zdjęcia, a wysokość z mapy. Bryła składa się
  z pierścieni ułożonych jeden nad drugim, każdy cofnięty o inną odległość. Tak powstaje przekrój
  z Błędnych Skał: szeroka stopa, wąska szyja, ciało w bruzdach i czapa wystająca nad korytarz.
  Liczby są na górze `rocks.py` (`PROFIL_T`, `PROFIL_D`), a bruzdy sąsiednich skał leżą na
  podobnych wysokościach, bo to te same warstwy piaskowca.
- **UV** mówi, który fragment obrazka trafia na dany punkt siatki. Wierzchy skał mają na sobie
  zdjęcie z góry, a ściany kafelek piaskowca.
- **Kolory wierzchołków** mnożą teksturę. Jeden kafelek piaskowca daje dzięki nim ściany w wielu
  odcieniach: glony i wilgoć na dole, mech na krawędziach, ciemne bruzdy.
- **Instancje**: 260 drzew to tylko 8 modeli. Karta graficzna dostaje siatkę raz i listę miejsc.
  Dostarczone drzewa miały po 14–28 tys. trójkątów, więc zostały przerzedzone do ok. 1 tys.
- **Kolizja** to osobny, ukryty obiekt `collision`. Schody są w nim gładką rampą. Oprócz gruntu
  i pokładu zawiera skały, barierki, pnie i ramę, bo inaczej dałoby się przez nie przejść.
  Ściana kolizji stoi przy stopie skały, a nie przy czapie, więc można wejść pod nawis.

Cała scena ma ok. 686 tys. trójkątów razem z instancjami (po kompresji).

## Etap 2: spacer

W React stan zmienia się po zdarzeniu. Tutaj co klatkę (ok. 60 razy na sekundę) wykonuje się cała
pętla: **wejście, fizyka, wyzwalacze, interfejs, obraz**.

- **Delta time**: prędkość to metry na sekundę, więc ruch mnożymy przez czas klatki.
- **Stały krok**: fizyka liczy się zawsze porcjami po 1/60 s, niezależnie od ekranu.
- **Kapsuła**: gracz to pionowy walec z zaokrąglonymi końcami. Ściany wypychają go w poziomie,
  a podłogę znajduje promień puszczony w dół. Stopnie do 0,45 m pokonuje sam.
- **BVH**: drzewo pudełek na trójkątach. Zamiast sprawdzać wszystkie 46 tys. trójkątów kolizji,
  odrzuca od razu całe gałęzie, których gracz nie dotyka.
- **Pułapka z kompresją**: meshopt zapisuje pozycje jako liczby całkowite. Trzeba je zamienić na
  `Float32`, zanim pomnoży się je przez macierz obiektu. Robi to `CollisionWorld.fromMesh`.

## Światło: pochmurno z lekką mgłą

![Porównanie w korytarzu](wynik/swiatlo/porownanie-korytarz.jpg)

Adres z `?nastroj=dawne` pokazuje oświetlenie sprzed zmian (z nową fakturą skał), tylko do porównań.

- **Wypalanie** to policzenie światła raz, powoli, w Blenderze (`bake.py`) i zapisanie wyniku w modelu.
  Każdy wierzchołek skał i gruntu wie, ile nieba widzi i ile światła odbija się od sąsiednich skał.
  Dlatego korytarze ciemnieją w głąb. Drzewa też zasłaniają niebo.
- **Niebo** jest liczone wzorem, bez zdjęcia. Liczby są w `mood.json`, wspólnym dla przeglądarki i Blendera.
  Po zmianie `horizon`, `zenith`, `power`, `skyLevel`, `ground`, `sun`, `sunColor` lub `sunDirection`
  trzeba wypalić światło od nowa. `exposure`, `fog`, `clouds`, `glow` i `fill` działają od razu.
- **Słońce** jest słabe i świeci na żywo. Mapa cieni jest rysowana od nowa tylko po przejściu kilku metrów.
- **Kładka i rośliny** nie mają wypalonego światła. Dostają światło nieba przyciemnione tak jak grunt pod nimi.
- `fill` to mała dolewka światła w najgłębszym cieniu. Nie wynika z fizyki, tylko z czytelności.

## Rama i pokój

Rama jest granicą świata i przypomina, że jesteśmy w dioramie. Ma 9 cm wysokości i 3 cm szerokości, czyli w spacerze 9 x 3 m.

- **Dąb** jest liczony w shaderze (`frame.ts`) tak, jak rośnie pień, więc słoje zgadzają się na ścianie, krawędzi i wierzchu.
  Mają naturalną wielkość: słój 3-4 mm to w spacerze ponad 30 cm.
- **Stopa** ramy ciągnie wilgoć od ściółki: jest ciemniejsza, a miejscami porastają ją glony i mech.
- **Podziałka ołówkiem** co 10 cm to współrzędne mapy, więc mówi też, w którym miejscu dioramy stoimy.
- **Pokój** nad ramą to jeden mały, rozmyty obrazek. Okna stoją po stronie słońca. Światło nadal liczy się z pochmurnego nieba.
  Adres z `?pokoj=nie` pokazuje samo niebo, do porównania.

## Powierzchnia skał

Shader to mały program, który karta graficzna uruchamia dla każdego piksela. Ten od skał jest w `rock.ts`.

- **Rzutowanie z trzech stron** (triplanar): faktura pada na skałę z góry i z dwóch boków, a shader miesza je
  według kierunku ściany. Dzięki temu nie rozciąga się w smugi pod okapami.
- **Jedna maska wilgoci** (wysokość nad ziemią, zagłębienia, szum) przyciemnia kamień, wygładza go i spłyca
  nierówności naraz. W Blenderze malujemy tylko suchy kamień, więc nic nie ciemnieje dwa razy.
- **Glony** to cienki nalot nisko na ścianach. **Mech** to osobna, matowa i wypukła warstwa na półkach
  i wierzchach. Najpierw wypełnia zagłębienia. Ze zdjęcia z góry bierzemy tylko to, gdzie rośnie.
- **Kałuże** rysuje shader gruntu tam, gdzie obrazek `dno.webp` ma wodę (1 piksel = 10 cm). Woda jest przezroczysta i brązowa: przy brzegu widać dno, na środku robi się
  ciemna. Odbija niebo tylko tam, gdzie nie zasłania go skała. Na komputerze skały i drzewa odbijają się
  naprawdę w jednej, najlepiej widocznej kałuży; pozostałe odbijają samo niebo.

  ![Dno przed i po](wynik/swiatlo/porownanie-dno.jpg)

- **Grunt** składa się z czterech skanów prawdziwej ziemi: piasek na ścieżkach i w przejściach, błoto przy wodzie,
  ściółka w lesie, a żwir pod okapami i w rynienkach. Dochodzi goła skała i mech. Na granicy wygrywa skan, który w danym punkcie jest wyższy, więc ziarna piasku wystają z błota.
  Mokry piasek jest ciemny i matowy, a błoto lśni. Skany są z Poly Haven na licencji CC0 (`wejscie/tekstury/ZRODLA.md`).

  ![Grunt przed i po](wynik/swiatlo/porownanie-grunt.jpg)

  Z bliska grunt ma prawdziwą głębię (parallax occlusion): shader idzie wzdłuż wzroku, aż trafi w grudkę, więc
  bliższe ziarna zasłaniają dalsze. Szczeliny są ciemne (liczy je `pack-ground`, siła: `GAPS`), a mokre błoto lśni tylko w dołkach. Siłę ustawiają `RELIEF`
  i `lumps()` w `rock.ts`. Telefon ma ciemne szczeliny i matowe błoto, ale bez głębi.

  ![Chropowatość przed i po](wynik/swiatlo/porownanie-chropowatosc.jpg)

  **Ślady butów** to nie rysunek na obrazku, tylko wzór podeszwy liczony w shaderze (`footprint`). Obrazek `slady` mówi
  każdej komórce, gdzie jest środek najbliższego śladu i w którą stronę patrzy, więc odcisk jest ostry także z bliska.
  Koleiny i rynienki są w obrazku `formy` (`findPrint` i `forms` w `rock.ts`). Kamyki, patyki i korzenie to prawdziwe bryły.

  ![Formy i drobiazgi przed i po](wynik/swiatlo/porownanie-formy.jpg)

- **Lustro** (`reflections.ts`): scenę rysujemy drugi raz, z kamery odbitej pod taflą. Kosztuje to drugie tyle
  trójkątów, ale tylko wtedy, gdy w kadrze jest woda. Po dopisaniu `?debug` widać ten koszt obok liczby FPS,
  a `?debug&lustro=nie` wyłącza lustro do porównania. Telefon rysuje bez lustra.
- **Drobne życie** (`life.ts`): krople spod okapów, nartniki na kałużach, roje muszek i opadające igły. Kropla, nartnik i liść
  robią na wodzie krąg (`rings.ts`). `?zycie=nie` wyłącza to wszystko do porównania.

  ![Lustro przed i po](wynik/swiatlo/porownanie-lustro.jpg)

- **Płynność**: najwięcej kosztuje grunt, bo jego wygląd liczy się osobno dla każdego piksela. Gdy komputer nie nadąża, spacer
  sam rysuje trochę mniej pikseli (`sharpness.ts`), a potem wraca do pełnej ostrości. `?ostro` to wyłącza. Żeby sprawdzić, co
  spowalnia, dopisz `?debug`, stań w wolnym miejscu i naciśnij **P**: w rogu pojawi się koszt każdej części w milisekundach.
- **Telefon** dostaje prostszą wersję: dwa rzuty zamiast trzech i bez drobnych szczegółów z bliska.
  `?lekko` włącza ją na komputerze.
- Faktura piaskowca powstaje w `textures.py`. Nie ma w niej cudzych zdjęć (skany ma tylko grunt).

## Etap 3: jak działają wyzwalacze

Wyzwalacz (trigger) to niewidzialna strefa, która zgłasza, że gracz wszedł, jest w środku albo
wyszedł. Tak w grach działają drzwi, dialogi i zmiany muzyki.

```ts
const triggers = new TriggerSystem([
  { id: 'polana', center: { x: 0, y: 1, z: 5 }, shape: { kind: 'cylinder', radius: 2, halfHeight: 1.2 } },
]);
const unsubscribe = triggers.subscribe(({ type, zone }) => console.log(type, zone.id));
triggers.update(player.position, eye, lookDirection); // co klatkę
```

1. **Kształt.** Walec sprawdza odległość w poziomie i osobno wysokość, więc strefa na kładce nie
   działa na kogoś pod nią. Kula sprawdza zwykłą odległość w 3D.
2. **Zdarzenia.** `enter` i `exit` przychodzą raz, `stay` w każdej klatce pomiędzy nimi.
   `subscribe` zwraca funkcję sprzątającą, jak `useEffect`.
3. **Histereza.** Wychodzi się na promieniu większym o 0,8 m niż ten, na którym się weszło.
   Bez tego podpowiedź migałaby komuś, kto stoi na granicy.
4. **Warunek patrzenia.** Iloczyn skalarny kierunku wzroku i kierunku do celu to cosinus kąta
   między nimi. Strefa z `look` działa tylko, gdy kąt mieści się w stożku. Używa tego głaz z mchem.

`triggers.ts` nie wie nic o HTML ani o punktach widokowych. Łączy je dopiero `main.ts`: na `enter`
pokazuje podpowiedź, na `exit` ją chowa. Ten sam moduł obsłuży dźwięki otoczenia.

**Nowy punkt widokowy:** dopisz obiekt w `viewpoints.ts` i uruchom `npm run check-walk`.

## Czego nie sprawdzono

- Płynności na prawdziwym telefonie. Zrzuty pochodzą z emulacji, która używa karty graficznej
  komputera. Jeśli telefon nie nadąży, zacznij od cieni i `setPixelRatio`, potem od tekstur KTX2.
