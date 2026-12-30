/**
 * Gracz: kapsuła, która chodzi po siatce kolizji. Czysta fizyka, bez klawiatury i kamery.
 */
import { Line3, Vector3 } from 'three';
import type { CollisionWorld } from './collision.ts';

export const EYE_HEIGHT = 1.7;
export const WALK_SPEED = 1.6; // m/s
export const RUN_SPEED = 4;
const RADIUS = 0.3;
const HEIGHT = 1.8;
const STEP = 0.45; // na tak wysoki stopień wchodzimy bez skakania
const GRAVITY = 12;
const FIXED_DT = 1 / 60;

export class Player {
  /** Położenie stóp. */
  readonly position = new Vector3();
  yaw = 0; // obrót w lewo/prawo, 0 = patrzy na północ (-z)
  pitch = 0;
  /** Czego chce gracz: x w prawo, y do przodu, długość 0..1, razy speed. */
  readonly wish = { x: 0, y: 0, speed: WALK_SPEED };

  private readonly spawn = new Vector3();
  private readonly velocity = new Vector3();
  private readonly segment = new Line3();
  private grounded = false;
  private accumulator = 0;
  private eyeY = 0;
  private readonly world: CollisionWorld;

  constructor(world: CollisionWorld) {
    this.world = world;
  }

  teleport(x: number, y: number, z: number): void {
    const floor = this.world.floorBelow(x, y + STEP, z);
    this.position.set(x, floor ?? y, z);
    this.spawn.copy(this.position);
    this.velocity.set(0, 0, 0);
    this.eyeY = this.position.y;
    this.grounded = true;
  }

  /**
   * Klatki trwają różnie (60 Hz, 120 Hz, zacięcie), a fizyka lubi stały krok. Zbieramy więc
   * czas i "wydajemy" go porcjami po 1/60 s. Dzięki temu chód jest wszędzie tak samo szybki.
   */
  update(delta: number): void {
    this.accumulator += Math.min(delta, 0.1); // po powrocie z innej karty nie nadrabiamy minut
    while (this.accumulator >= FIXED_DT) {
      this.step(FIXED_DT);
      this.accumulator -= FIXED_DT;
    }
    // oko dogania stopy łagodnie, więc schody nie szarpią obrazem
    this.eyeY += (this.position.y - this.eyeY) * (1 - Math.exp(-14 * delta));
  }

  eye(target: Vector3): Vector3 {
    return target.set(this.position.x, this.eyeY + EYE_HEIGHT, this.position.z);
  }

  lookDirection(target: Vector3): Vector3 {
    const c = Math.cos(this.pitch);
    return target.set(-Math.sin(this.yaw) * c, Math.sin(this.pitch), -Math.cos(this.yaw) * c);
  }

  step(dt: number): void {
    const { wish, velocity, position, segment } = this;
    // kierunek z układu gracza do świata
    const sin = Math.sin(this.yaw);
    const cos = Math.cos(this.yaw);
    const targetX = (wish.x * cos - wish.y * sin) * wish.speed;
    const targetZ = (-wish.x * sin - wish.y * cos) * wish.speed;
    const ease = 1 - Math.exp(-(this.grounded ? 10 : 2) * dt); // miękki start i zatrzymanie
    velocity.x += (targetX - velocity.x) * ease;
    velocity.z += (targetZ - velocity.z) * ease;
    position.x += velocity.x * dt;
    position.z += velocity.z * dt;

    // Ściany. Dół kapsuły zaczyna się nad stopniem, więc niskie progi jej nie zatrzymują.
    for (let i = 0; i < 3; i++) {
      segment.start.set(position.x, position.y + STEP + RADIUS, position.z);
      segment.end.set(position.x, position.y + HEIGHT - RADIUS, position.z);
      if (!this.world.pushOut(segment, RADIUS)) break;
      position.x = segment.start.x;
      position.z = segment.start.z;
    }

    // Podłoga: promień w dół z wysokości stopnia
    const floor = this.world.floorBelow(position.x, position.y + STEP, position.z);
    const snap = this.grounded ? STEP : 0.02; // schodząc po schodach trzymamy się ziemi
    if (floor !== null && position.y - floor <= snap && velocity.y <= 0) {
      position.y = floor;
      velocity.y = 0;
      this.grounded = true;
    } else {
      this.grounded = false;
      velocity.y -= GRAVITY * dt;
      position.y += velocity.y * dt;
      if (floor !== null && position.y < floor) {
        position.y = floor;
        velocity.y = 0;
        this.grounded = true;
      }
    }
    // siatka bezpieczeństwa: gdyby gracz jednak wypadł ze świata, wraca na start
    if (position.y < -10) this.teleport(this.spawn.x, this.spawn.y, this.spawn.z);
  }
}
