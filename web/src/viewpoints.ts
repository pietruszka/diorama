/**
 * Punkty widokowe: same dane. Pozycje w metrach w układzie three.js
 * (x w prawo, y w górę, z na południe, środek dioramy = 0,0).
 * Zmieniasz treść karty? Tylko tutaj. Po zmianie pozycji uruchom `npm run check-walk`.
 */
import type { Vec3 } from './triggers.ts';

export interface Viewpoint {
  id: string;
  position: Vec3; // na podłodze
  radius: number;
  title: string;
  text: string;
  /** Na co spojrzeć podczas czytania. */
  lookAt: Vec3;
  /** Podpowiedź tylko wtedy, gdy gracz patrzy mniej więcej w stronę lookAt (kąt stożka w stopniach). */
  lookCone?: number;
}

/** Współrzędne mapy (0..120, 0..90, jak w wejscie/) na współrzędne świata. */
const at = (mapX: number, mapY: number, y: number): Vec3 => ({ x: mapX - 60, y, z: mapY - 45 });

/** Start: platforma NW, przodem wzdłuż kładki. */
export const START = { position: at(21.4, 21.98, 4.4), lookAt: at(39.3, 28.2, 5.4) };

export const VIEWPOINTS: readonly Viewpoint[] = [
  {
    id: 'platforma-nw',
    position: at(20.7, 18.9, 4.4),
    radius: 1.5,
    title: 'Po co tu kładka?',
    text:
      'Kładka chroni przede wszystkim to, co pod nią. Setki butów ubijają glebę, przez co woda ' +
      'nie wsiąka, tylko spływa i zabiera ziemię ze sobą. Mech i runo wydeptane w jeden sezon ' +
      'potrafią odrastać latami. Na podniesionych deskach człowiek przechodzi, a rośliny dalej ' +
      'dostają światło i deszcz.',
    lookAt: at(33, 26, 3.6),
  },
  {
    id: 'skala-z-mchem',
    position: at(44.4, 12.7, 1.43),
    radius: 1.7,
    title: 'Mech i porost to nie to samo',
    text:
      'Mech jest rośliną, ale nie ma prawdziwych korzeni. Trzyma się skały chwytnikami, a wodę ' +
      'chłonie całą powierzchnią. Porost to spółka grzyba z glonem lub sinicą: grzyb daje ' +
      'schronienie, partner produkuje pokarm. Wiele porostów skorupiastych przyrasta o mniej niż ' +
      'milimetr rocznie, więc większa plama może mieć dziesiątki lat.',
    lookAt: at(47.6, 9.2, 2.4),
    lookCone: 75,
  },
  {
    id: 'przejscie',
    position: at(70.1, 31.2, 3.7),
    radius: 1.6,
    title: 'Dlaczego skała dzieli się na bloki?',
    text:
      'Granit pęka wzdłuż w miarę regularnych szczelin, które geolodzy nazywają ciosem. Woda ' +
      'wnika w nie i powoli rozkłada minerały. Narożniki są atakowane z kilku stron naraz, więc ' +
      'znikają najszybciej i kanciasty blok robi się obły. To wietrzenie kuliste.',
    lookAt: at(69.6, 38, 5.6),
  },
  {
    id: 'srodek-kladki',
    position: at(67.0, 50.4, 3.4),
    radius: 1.6,
    title: 'Skała z głębi ziemi',
    text:
      'Granit powstał z magmy, która zastygała bardzo powoli, głęboko pod powierzchnią. Dzięki ' +
      'temu kryształy zdążyły urosnąć i widać je gołym okiem: szary, szklisty kwarc, jasny lub ' +
      'różowawy skaleń i błyszczącą mikę. Na powierzchnię trafił dopiero wtedy, gdy erozja ' +
      'usunęła leżące wyżej skały.',
    lookAt: at(59.5, 47, 6.5),
  },
  {
    id: 'szczelina',
    position: at(61.7, 66.6, 0.94),
    radius: 1.8,
    title: 'Lód, który rozsadza skałę',
    text:
      'Woda, zamarzając, zwiększa objętość o około 9 procent. Gdy wypełnia szczelinę, lód napiera ' +
      'na ściany i odrobinę ją poszerza. Po tysiącach zim z rysy robi się przejście. Na dnie jest ' +
      'chłodniej i wilgotniej niż na górze, dlatego dobrze czują się tu mchy i paprocie.',
    lookAt: at(61.6, 58, 3.5),
  },
  {
    id: 'brzeg-lasu',
    position: at(112.6, 31.2, 1.07),
    radius: 1.8,
    title: 'Świerk i drzewa liściaste',
    text:
      'Świerk trzyma igły przez kilka lat. Są wąskie i pokryte woskiem, więc tracą mało wody, gdy ' +
      'zimą ziemia jest zamarznięta. Drzewa liściaste wolą na ten czas zrzucić liście. Świerk ' +
      'korzeni się przeważnie płytko i szeroko, dlatego silny wiatr łatwiej go wywraca.',
    lookAt: at(117, 22, 5),
  },
  {
    id: 'platforma-se',
    position: at(109.6, 67.4, 3.5),
    radius: 1.6,
    title: 'Porosty badają powietrze',
    text:
      'Porosty chłoną wodę prosto z powietrza i deszczu, razem z tym, co w nich jest. Wiele ' +
      'gatunków źle znosi dwutlenek siarki, więc po tym, które rosną w okolicy, można ocenić ' +
      'czystość powietrza. Służy do tego skala porostowa. Najwrażliwsze są zwykle porosty ' +
      'krzaczkowate, zwisające z gałęzi jak brody.',
    lookAt: at(98, 69, 5.5),
  },
];
