/** Sterowanie. Zamienia klawiaturę, mysz i dotyk na dwie rzeczy: chęć ruchu i obrót widoku. */
import { RUN_SPEED, WALK_SPEED, type Player } from './player.ts';

const MOUSE_SPEED = 0.0021; // radiany na piksel
const TOUCH_SPEED = 0.0052;
const MAX_PITCH = 1.45;
const JOYSTICK_RADIUS = 56;

export const isTouchDevice = matchMedia('(pointer: coarse)').matches;

export class Input {
  enabled = false;
  private readonly keys = new Set<string>();
  private stick: { id: number; x: number; y: number } | null = null;
  private look: { id: number; x: number; y: number } | null = null;
  private stickX = 0;
  private stickY = 0;
  private readonly joystick = document.querySelector<HTMLElement>('#joystick')!;
  private readonly knob = this.joystick.querySelector('i')!;
  private readonly player: Player;

  constructor(player: Player, canvas: HTMLCanvasElement) {
    this.player = player;
    // e.code to miejsce klawisza, nie litera: WASD działa też na innych układach klawiatury
    addEventListener('keydown', (e) => this.keys.add(e.code));
    addEventListener('keyup', (e) => this.keys.delete(e.code));
    addEventListener('blur', () => this.reset());
    addEventListener('mousemove', (e) => {
      if (this.enabled && document.pointerLockElement === canvas) {
        this.turn(e.movementX * MOUSE_SPEED, e.movementY * MOUSE_SPEED);
      }
    });
    canvas.addEventListener('pointerdown', this.onDown);
    canvas.addEventListener('pointermove', this.onMove);
    for (const type of ['pointerup', 'pointercancel'] as const) canvas.addEventListener(type, this.onUp);
    canvas.addEventListener('contextmenu', (e) => e.preventDefault());
  }

  /** Puszcza wszystko, np. przy otwarciu karty. Inaczej gracz szedłby dalej sam. */
  reset(): void {
    this.keys.clear();
    this.stick = this.look = null;
    this.stickX = this.stickY = 0;
    this.joystick.classList.remove('on', 'run');
  }

  /** Wołane co klatkę, przed fizyką. */
  apply(): void {
    const { wish } = this.player;
    wish.x = wish.y = 0;
    wish.speed = WALK_SPEED;
    if (!this.enabled) return;
    if (this.stick) {
      const tilt = Math.hypot(this.stickX, this.stickY);
      const run = tilt > 0.95;
      this.joystick.classList.toggle('run', run);
      wish.x = this.stickX;
      wish.y = this.stickY;
      wish.speed = run ? RUN_SPEED : WALK_SPEED;
      return;
    }
    const key = (...codes: string[]) => (codes.some((c) => this.keys.has(c)) ? 1 : 0);
    wish.x = key('KeyD', 'ArrowRight') - key('KeyA', 'ArrowLeft');
    wish.y = key('KeyW', 'ArrowUp') - key('KeyS', 'ArrowDown');
    const length = Math.hypot(wish.x, wish.y);
    if (length > 1) { // po skosie nie szybciej niż prosto
      wish.x /= length;
      wish.y /= length;
    }
    if (key('ShiftLeft', 'ShiftRight')) wish.speed = RUN_SPEED;
  }

  private turn(dx: number, dy: number): void {
    this.player.yaw -= dx;
    this.player.pitch = Math.max(-MAX_PITCH, Math.min(MAX_PITCH, this.player.pitch - dy));
  }

  private readonly onDown = (e: PointerEvent): void => {
    if (!this.enabled || e.pointerType === 'mouse') return;
    (e.target as Element).setPointerCapture(e.pointerId);
    const point = { id: e.pointerId, x: e.clientX, y: e.clientY };
    if (e.clientX < innerWidth / 2 && !this.stick) {
      this.stick = point; // joystick pojawia się dokładnie tam, gdzie spadł kciuk
      this.stickX = this.stickY = 0;
      this.joystick.style.left = `${e.clientX}px`;
      this.joystick.style.top = `${e.clientY}px`;
      this.knob.style.transform = '';
      this.joystick.classList.add('on');
    } else if (!this.look) {
      this.look = point;
    }
  };

  private readonly onMove = (e: PointerEvent): void => {
    if (e.pointerId === this.stick?.id) {
      let x = (e.clientX - this.stick.x) / JOYSTICK_RADIUS;
      let y = (e.clientY - this.stick.y) / JOYSTICK_RADIUS;
      const length = Math.max(1, Math.hypot(x, y));
      x /= length;
      y /= length;
      this.stickX = x;
      this.stickY = -y;
      this.knob.style.transform = `translate(${x * JOYSTICK_RADIUS}px, ${y * JOYSTICK_RADIUS}px)`;
    } else if (e.pointerId === this.look?.id) {
      this.turn((e.clientX - this.look.x) * TOUCH_SPEED, (e.clientY - this.look.y) * TOUCH_SPEED);
      this.look.x = e.clientX;
      this.look.y = e.clientY;
    }
  };

  private readonly onUp = (e: PointerEvent): void => {
    if (e.pointerId === this.stick?.id) {
      this.stick = null;
      this.joystick.classList.remove('on', 'run');
    }
    if (e.pointerId === this.look?.id) this.look = null;
  };
}
