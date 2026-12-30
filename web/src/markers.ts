/** Delikatne słupy światła w miejscach punktów widokowych. Odwiedzone lekko przygasają. */
import { AdditiveBlending, CylinderGeometry, DoubleSide, Group, Mesh, MeshBasicMaterial, RingGeometry, ShaderMaterial, Scene } from 'three';
import type { Viewpoint } from './viewpoints.ts';

const beam = new CylinderGeometry(0.16, 0.24, 2.6, 20, 1, true).translate(0, 1.3, 0);
const ring = new RingGeometry(0.34, 0.42, 40).rotateX(-Math.PI / 2).translate(0, 0.04, 0);

class Marker {
  readonly group = new Group();
  visited = false;
  private level = 1;
  private readonly beam = new ShaderMaterial({
    transparent: true, depthWrite: false, side: DoubleSide, blending: AdditiveBlending,
    uniforms: { strength: { value: 1 } },
    // Brzeg słupa jest miękki (normalna bokiem do oka = przezroczysto), a z bliska słup znika,
    // żeby nie świecić w twarz komuś, kto właśnie w nim stanął.
    vertexShader: /* glsl */ `
      varying float vH; varying float vSoft;
      void main() {
        vH = uv.y;
        vec4 p = modelViewMatrix * vec4(position, 1.0);
        float facing = abs(dot(normalize(normalMatrix * normal), normalize(p.xyz)));
        float centerDistance = length((modelViewMatrix * vec4(0.0, 1.3, 0.0, 1.0)).xyz);
        vSoft = facing * facing * smoothstep(1.0, 3.5, centerDistance);
        gl_Position = projectionMatrix * p;
      }`,
    fragmentShader: `uniform float strength; varying float vH; varying float vSoft;
      void main() { gl_FragColor = vec4(1.0, 0.83, 0.5, strength * vSoft * pow(1.0 - vH, 1.6) * 0.5); }`,
  });
  private readonly ring = new MeshBasicMaterial({ color: '#ffdf9e', transparent: true, depthWrite: false });

  constructor(v: Viewpoint) {
    this.group.position.set(v.position.x, v.position.y, v.position.z);
    this.group.add(new Mesh(beam, this.beam), new Mesh(ring, this.ring));
  }

  update(time: number, delta: number): void {
    this.level += ((this.visited ? 0.38 : 1) - this.level) * Math.min(1, delta * 1.5);
    const pulse = 0.85 + 0.15 * Math.sin(time * 1.6);
    this.beam.uniforms.strength.value = this.level * pulse;
    this.ring.opacity = this.level * pulse * 0.8;
  }
}

export class Markers {
  private readonly byId = new Map<string, Marker>();

  constructor(scene: Scene, viewpoints: readonly Viewpoint[]) {
    for (const v of viewpoints) {
      const marker = new Marker(v);
      this.byId.set(v.id, marker);
      scene.add(marker.group);
    }
  }

  markVisited(id: string): void {
    this.byId.get(id)!.visited = true;
  }

  update(time: number, delta: number): void {
    for (const marker of this.byId.values()) marker.update(time, delta);
  }
}
