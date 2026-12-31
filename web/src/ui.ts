/** Nakładka HTML: ekran startowy i pauza, podpowiedź, karta. Nie wie nic o three.js. */
import type { Viewpoint } from './viewpoints.ts';

const $ = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;

export class Ui {
  onStart = () => {};
  onOpen = () => {};
  onClose = () => {};
  onMood = () => {};

  private readonly start = $('#start');
  private readonly startButton = $<HTMLButtonElement>('#start-button');
  private readonly mood = $<HTMLButtonElement>('#mood');
  private readonly prompt = $<HTMLButtonElement>('#prompt');
  private readonly card = $('#card');
  private readonly closeButton = $<HTMLButtonElement>('#card-close');

  constructor(touch: boolean) {
    document.body.classList.toggle('touch', touch);
    this.prompt.textContent = touch ? 'Dotknij, aby przeczytać' : 'Naciśnij E, aby przeczytać';
    this.closeButton.textContent = touch ? 'Idę dalej' : 'Idę dalej (E)';
    this.startButton.addEventListener('click', () => this.onStart());
    this.mood.addEventListener('click', () => {
      this.onMood();
      this.mood.blur(); // żeby spacja i Enter nie przełączały światła podczas spaceru
    });
    this.prompt.addEventListener('click', () => this.onOpen());
    // dotknięcie karty albo przycisku zamyka; zdarzenie "click" nie odpala się po przewinięciu tekstu
    this.card.addEventListener('click', () => this.onClose());
  }

  showMood(label: string): void {
    this.mood.textContent = `Światło: ${label}`;
  }

  progress(ratio: number): void {
    this.startButton.textContent = `Wczytywanie… ${Math.round(ratio * 100)}%`;
  }

  ready(): void {
    this.startButton.disabled = false;
    this.startButton.textContent = 'Zacznij spacer';
    this.startButton.focus();
  }

  fail(message: string): void {
    this.startButton.textContent = message;
  }

  showStart(paused: boolean): void {
    this.start.hidden = false;
    document.body.classList.remove('walking');
    if (paused) this.startButton.textContent = 'Wróć na szlak';
  }

  hideStart(): void {
    this.start.hidden = true;
    document.body.classList.add('walking');
  }

  showPrompt(visible: boolean): void {
    this.prompt.hidden = !visible;
  }

  showCard(v: Viewpoint): void {
    $('#card-title').textContent = v.title;
    $('#card-text').textContent = v.text;
    this.card.hidden = false;
    this.closeButton.focus();
  }

  hideCard(): void {
    this.card.hidden = true;
    this.closeButton.blur();
  }
}
