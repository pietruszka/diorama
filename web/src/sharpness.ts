/**
 * Ostrość dopasowana do komputera: gdy brakuje płynności, rysujemy trochę mniej pikseli, a gdy jest zapas, wracamy.
 *
 * Prawie cały koszt klatki to liczenie pikseli, więc 15% mniej w każdą stronę daje ok. 28% szybszy obraz,
 * a na gęstym ekranie trudno to zauważyć. Zwlekamy ze zmianami, żeby obraz nie skakał tam i z powrotem.
 */
const STEPS = [1, 0.85, 0.72, 0.6];
const SLOW = 1 / 50;   // wolniej niż 50 klatek na sekundę: zmniejszamy
const TARGET = 1 / 56; // po powrocie na wyższy poziom tyle ma trwać klatka
const WINDOW = 1;      // s, z ilu sekund liczymy średnią

export class Sharpness {
  private step = 0;
  private time = 0;
  private frames = 0;
  private slowFor = 0;
  private calm = 0;      // ile sekund z rzędu jest płynnie
  private patience = 15; // po ilu spokojnych sekundach próbujemy ostrzej; po nieudanej próbie dłużej
  private sinceRaise = Infinity;
  private readonly apply: () => void;

  constructor(apply: () => void) {
    this.apply = apply;
  }

  get scale(): number {
    return STEPS[this.step];
  }

  update(delta: number): void {
    if (delta <= 0 || delta >= 0.25) return; // karta w tle albo pojedyncze zacięcie, a nie wolne rysowanie
    this.time += delta;
    this.frames++;
    if (this.time < WINDOW) return;
    const frame = this.time / this.frames;
    this.sinceRaise += this.time;
    this.slowFor = frame > SLOW ? this.slowFor + 1 : 0;
    this.calm = frame < TARGET ? this.calm + this.time : 0;
    this.time = this.frames = 0;

    if (this.slowFor >= 2 && this.step < STEPS.length - 1) {
      if (this.sinceRaise < 10) this.patience = Math.min(this.patience * 2, 240);
      this.change(1);
    } else if (this.step > 0) {
      // ekran 120 Hz pokazuje zapas wprost; na 60 Hz trzeba po prostu spróbować
      const expected = frame * (STEPS[this.step - 1] / this.scale) ** 2;
      if (this.calm > (expected < TARGET ? 3 : this.patience)) {
        this.sinceRaise = 0;
        this.change(-1);
      }
    }
  }

  private change(by: number): void {
    this.step += by;
    this.slowFor = this.calm = 0;
    this.apply();
  }
}
