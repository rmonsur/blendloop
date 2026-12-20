// three.js viewer for the locked voxel challenge (site/play).
// Plain scene: matching camera from framing.py, flat lights, no post effects.

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const VIEW_SIZE = 560;
const BACKGROUND = 0x232d3d;
const SELECTION_COLOR = 0x5eead4;
const GROUND_PLANE = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
const NEAR = 0.1;
const FAR = 200;

/**
 * Blender Z-up (x, y, z) -> three.js Y-up (x, z, -y).
 * @param {number[]} location
 * @returns {THREE.Vector3}
 */
function toThree(location) {
  return new THREE.Vector3(location[0], location[2], -location[1]);
}

/**
 * @param {string} name
 * @returns {string}
 */
function cleanName(name) {
  return String(name).replace(/[^A-Za-z0-9]/g, '');
}

/**
 * @param {HTMLCanvasElement} canvas
 * @param {{location: number[], target: number[], lens_mm: number, sensor_width: number}} cameraConfig
 * @param {string[]} movableObjects
 */
export function createViewer(canvas, cameraConfig, movableObjects) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(VIEW_SIZE, VIEW_SIZE, false);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(BACKGROUND);

  const aspect = 1.0;
  const sensorHeight = cameraConfig.sensor_width / aspect;
  const fovDeg = THREE.MathUtils.radToDeg(
    2 * Math.atan((sensorHeight / 2) / cameraConfig.lens_mm),
  );
  const camera = new THREE.PerspectiveCamera(fovDeg, aspect, NEAR, FAR);
  camera.position.copy(toThree(cameraConfig.location));
  camera.lookAt(toThree(cameraConfig.target));

  scene.add(new THREE.HemisphereLight(0xf2f5ff, 0x3a4556, 1.35));
  const key = new THREE.DirectionalLight(0xfff2e6, 2.1);
  key.position.set(8, 9, 7);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xbcd2ff, 0.5);
  fill.position.set(-6, 6, -8);
  scene.add(fill);

  const raycaster = new THREE.Raycaster();
  const nodes = new Map();
  let selectedName = null;
  let selectionBox = null;

  /**
   * @param {string} url
   * @returns {Promise<number>}
   */
  function loadGlb(url) {
    return new Promise((resolve, reject) => {
      new GLTFLoader().load(url, (gltf) => {
        scene.add(gltf.scene);
        for (const name of movableObjects) {
          let match = null;
          gltf.scene.traverse((child) => {
            if (!match && cleanName(child.name) === name) match = child;
          });
          if (match) nodes.set(name, match);
        }
        resolve(nodes.size);
      }, undefined, reject);
    });
  }

  /**
   * @param {object} state
   */
  function setState(state) {
    for (const [name, node] of nodes) {
      const entry = state.objects[name];
      if (!entry) continue;
      const loc = entry.location || [0, 0, 0];
      const rot = entry.rotation_euler_deg || [0, 0, 0];
      const scale = entry.scale || [1, 1, 1];
      node.position.set(loc[0], loc[2], -loc[1]);
      node.rotation.set(0, THREE.MathUtils.degToRad(rot[2]), 0);
      node.scale.set(scale[0], scale[2], scale[1]);
    }
    if (selectionBox && selectedName && nodes.has(selectedName)) {
      selectionBox.setFromObject(nodes.get(selectedName));
    }
  }

  /**
   * @param {string|null} name
   */
  function select(name) {
    selectedName = name;
    if (!name || !nodes.has(name)) {
      if (selectionBox) selectionBox.visible = false;
      return;
    }
    if (!selectionBox) {
      selectionBox = new THREE.BoxHelper(nodes.get(name), SELECTION_COLOR);
      scene.add(selectionBox);
    } else {
      selectionBox.setFromObject(nodes.get(name));
    }
    selectionBox.visible = true;
  }

  /**
   * @param {PointerEvent} event
   * @returns {THREE.Vector2}
   */
  function pointerNdc(event) {
    const rect = canvas.getBoundingClientRect();
    return new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
  }

  /**
   * @param {PointerEvent} event
   * @returns {{name: string, point: THREE.Vector3}|null}
   */
  function hitTest(event) {
    raycaster.setFromCamera(pointerNdc(event), camera);
    const roots = Array.from(nodes.values());
    const hits = raycaster.intersectObjects(roots, true);
    if (!hits.length) return null;
    let current = hits[0].object;
    while (current && !roots.includes(current)) current = current.parent;
    if (!current) return null;
    const entry = Array.from(nodes.entries()).find(([, node]) => node === current);
    return entry ? { name: entry[0], point: hits[0].point } : null;
  }

  /**
   * @param {PointerEvent} event
   * @returns {THREE.Vector3|null}
   */
  function groundPoint(event) {
    raycaster.setFromCamera(pointerNdc(event), camera);
    const target = new THREE.Vector3();
    return raycaster.ray.intersectPlane(GROUND_PLANE, target) ? target : null;
  }

  /**
   * @param {string} name
   * @returns {THREE.Vector3|null}
   */
  function nodePosition(name) {
    const node = nodes.get(name);
    return node ? node.position.clone() : null;
  }

  function render() {
    renderer.render(scene, camera);
  }

  return { loadGlb, setState, select, hitTest, groundPoint, nodePosition, render, nodeCount: () => nodes.size };
}
