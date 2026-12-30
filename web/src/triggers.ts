/**
 * Wyzwalacze (triggery): niewidzialne strefy, które zgłaszają "gracz wszedł / jest / wyszedł".
 *
 * Moduł nie zna DOM, three.js ani punktów widokowych. Dostaje pozycję i kierunek patrzenia,
 * oddaje zdarzenia. Tak samo obsłużysz nim drzwi, dźwięk lasu albo zapis stanu gry.
 */
export interface Vec3 { x: number; y: number; z: number }

export type Shape =
  /** Walec: odległość liczona w poziomie, a wysokość osobno. Dobry dla stref, po których się chodzi. */
  | { kind: 'cylinder'; radius: number; halfHeight: number }
  /** Kula: zwykła odległość w 3D. */
  | { kind: 'sphere'; radius: number };

export interface Zone {
  id: string;
  center: Vec3;
  shape: Shape;
  /** O tyle metrów dalej trzeba odejść, żeby wyjść (histereza). Domyślnie 0,8. */
  exitMargin?: number;
  /** Opcjonalnie: strefa działa tylko, gdy gracz patrzy w stronę celu. */
  look?: { target: Vec3; coneAngleDeg: number };
}

export type TriggerEventType = 'enter' | 'stay' | 'exit';
export interface TriggerEvent { type: TriggerEventType; zone: Zone }
export type TriggerListener = (event: TriggerEvent) => void;

const DEFAULT_EXIT_MARGIN = 0.8;

function isInside(zone: Zone, p: Vec3, margin: number): boolean {
  const dx = p.x - zone.center.x;
  const dy = p.y - zone.center.y;
  const dz = p.z - zone.center.z;
  const r = zone.shape.radius + margin;
  if (zone.shape.kind === 'sphere') return dx * dx + dy * dy + dz * dz <= r * r;
  return dx * dx + dz * dz <= r * r && Math.abs(dy) <= zone.shape.halfHeight + margin;
}

/**
 * Czy kierunek patrzenia mieści się w stożku? Iloczyn skalarny dwóch wektorów o długości 1
 * to cosinus kąta między nimi: 1 = prosto na cel, 0 = bokiem, -1 = plecami.
 */
export function isLookingAt(eye: Vec3, look: Vec3, target: Vec3, coneAngleDeg: number): boolean {
  const x = target.x - eye.x;
  const y = target.y - eye.y;
  const z = target.z - eye.z;
  const length = Math.hypot(x, y, z) || 1;
  const dot = (look.x * x + look.y * y + look.z * z) / length;
  return dot >= Math.cos((coneAngleDeg * Math.PI) / 180);
}

export class TriggerSystem {
  private readonly zones: readonly Zone[];
  private readonly active = new Set<string>();
  private readonly listeners = new Set<TriggerListener>();

  constructor(zones: readonly Zone[]) {
    this.zones = zones;
  }

  /** Zwraca funkcję, która wypisuje słuchacza (jak cleanup w useEffect). */
  subscribe(listener: TriggerListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  /** Wołane co klatkę. position: stopy gracza, eye i look: oko i kierunek wzroku (długość 1). */
  update(position: Vec3, eye: Vec3, look: Vec3): void {
    for (const zone of this.zones) {
      const was = this.active.has(zone.id);
      // Kto jest już w środku, wychodzi dopiero na większym promieniu. Bez tego stojąc na
      // granicy dostawałby na przemian enter i exit, a podpowiedź by migała.
      const margin = was ? (zone.exitMargin ?? DEFAULT_EXIT_MARGIN) : 0;
      const cone = zone.look && zone.look.coneAngleDeg + (was ? 10 : 0);
      const now =
        isInside(zone, position, margin) &&
        (!zone.look || isLookingAt(eye, look, zone.look.target, cone!));
      if (now && !was) {
        this.active.add(zone.id);
        this.emit({ type: 'enter', zone });
      } else if (now) {
        this.emit({ type: 'stay', zone });
      } else if (was) {
        this.active.delete(zone.id);
        this.emit({ type: 'exit', zone });
      }
    }
  }

  private emit(event: TriggerEvent): void {
    for (const listener of this.listeners) listener(event);
  }
}
