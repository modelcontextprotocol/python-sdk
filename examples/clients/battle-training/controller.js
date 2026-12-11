// battle.training Armor controller — "noble-pika" (Season 3, rules s3.0.1).
//
// Derived from the official starter (https://api.battle.training/starters/controller.js)
// and improved: it respects the 2 s startup window (no movement orders while
// o.canMove is false), focuses all fire on the weakest visible enemy, uses a
// drone as a spotter for a missile carrier (the lock lives on the unit:
// u.lockTarget / u.lockTicks, and a tick without `target` resets it),
// holds MBTs still while they shoot (direct guns spread 0 when halted and
// steady), and sends MBTs home to resupply when their 18 rounds run low.
// Squad: MBT + missile + drone + scout (12 points).
//
// Local test (node local-test.mjs, official SDK):
//   node local-test.mjs controller.js --rules s3 --seeds 20 --vs brawler,holder,random,hunter

const FP = 65536;
const FULL = 4096;

let rules, map, side, spawn;
let sayAt = 0;

function dist(ax, ay, bx, by) { return Math.hypot(bx - ax, by - ay); }
function angleTo(ax, ay, bx, by) { return Math.round((Math.atan2(by - ay, bx - ax) / (2 * Math.PI)) * FULL) & (FULL - 1); }
function angDiff(a, b) { let d = (b - a) & (FULL - 1); return d > FULL / 2 ? d - FULL : d; }
// a hull can enter a tile whose class has a speed above zero in the rules
function passable(x, y) {
  const tx = Math.floor(x / FP), ty = Math.floor(y / FP);
  if (tx < 0 || ty < 0 || tx >= map.width || ty >= map.height) return false;
  return (rules.terrainSpeed[map.terrain[ty * map.width + tx]] ?? 0) > 0;
}
function pickObjective(objectives, x, y) {
  let best = null, score = -1;
  for (const o of objectives || []) {
    if (o.owner === side && o.state === "held") continue;
    const s = o.weight / (1 + dist(x, y, o.x, o.y) / FP);
    if (s > score) { score = s; best = o; }
  }
  return best ? [best.x, best.y] : [Math.floor(map.width / 2) * FP + FP / 2, Math.floor(map.height / 2) * FP + FP / 2];
}
// steer towards a goal while fanning out around impassable tiles; returns [steer, throttle] or null
function steerTo(u, gx, gy) {
  const spec = rules.units[u.kind];
  const want0 = angleTo(u.x, u.y, gx, gy);
  const offsets = [0, 341, -341, 683, -683, 1024, -1024];
  for (const off of offsets) {
    const a = (want0 + off) & (FULL - 1);
    const rad = (a / FULL) * 2 * Math.PI;
    if (passable(u.x + Math.cos(rad) * FP * 1.5, u.y + Math.sin(rad) * FP * 1.5)) {
      const d = angDiff(u.heading, a);
      return [
        Math.max(-FP, Math.min(FP, Math.round((d / spec.turnRate) * FP))),
        Math.abs(d) > 512 ? Math.round(FP * 0.2) : FP,
      ];
    }
  }
  return null;
}

globalThis.controller = {
  draft(h) {
    const d = h.draft;
    if (!d) return undefined;
    const pick = ["mbt", "missile", "drone", "scout"];
    const cost = pick.reduce((c, k) => c + (d.costs[k] ?? 99), 0);
    return cost <= d.budget && pick.every(k => d.roster.includes(k)) ? pick : undefined;
  },

  hello(h) {
    rules = h.rules; map = h.map; side = h.side;
    const s = h.map.spawns[side];
    spawn = [s[0] * FP + FP / 2, s[1] * FP + FP / 2];
  },

  tick(o) {
    const units = [];
    // focus target: weakest visible ground enemy (MBT guns cannot hit drones)
    let focus = null;
    for (const c of o.contacts) {
      if (c.kind === "drone") continue;
      if (!focus || c.hpFrac < focus.hpFrac) focus = c;
    }
    if (!focus && o.contacts.length) focus = o.contacts[0];

    // missile lock bookkeeping: the engine tracks it on the unit itself
    // (u.lockTarget / u.lockTicks); a tick without `target` resets it, so the
    // missile below sends `target` every tick. Fire needs the lock complete
    // AND the gun reloaded: firing on a reloading gun is refused.
    const lockNeeded = (rules.units.missile && rules.units.missile.gun.lockTicks) || 40;

    for (const u of o.units) {
      if (!u.alive) continue;
      const spec = rules.units[u.kind];
      const order = { id: u.id };
      const inRange = focus ? dist(u.x, u.y, focus.x, focus.y) : Infinity;

      if (u.kind === "drone") {
        // spotter: hover near the focus target (or the centre) and stay alive
        const gx = focus ? focus.x : Math.floor(map.width / 2) * FP;
        const gy = focus ? focus.y : Math.floor(map.height / 2) * FP;
        if (o.canMove) {
          const d = dist(u.x, u.y, gx, gy);
          if (d > 12 * FP) {
            const s = steerTo(u, gx, gy);
            if (s) { order.steer = s[0]; order.throttle = s[1]; }
          } else if (u.blocked) { order.throttle = -FP; order.steer = FP; }
        }
        // drones have no weapon: never send fire (refused: no_weapon)
      } else if (u.kind === "scout") {
        // objective runner: capture, and pepper anything close with the MG
        const goal = pickObjective(o.objectives, u.x, u.y);
        if (o.canMove && goal) {
          const s = steerTo(u, goal[0], goal[1]);
          if (s) { order.steer = s[0]; order.throttle = s[1]; }
          if (u.blocked) { order.throttle = -FP; order.steer = FP; }
        }
        if (focus && spec.gun.mode === "direct") {
          order.aimAt = [focus.x, focus.y];
          const aimed = Math.abs(angDiff(u.turret, angleTo(u.x, u.y, focus.x, focus.y))) <= spec.gun.aimTolerance;
          if (u.reload === 0 && aimed && inRange <= spec.gun.maxRange) order.fire = true;
        }
      } else if (u.kind === "missile") {
        // keep the lock alive every tick; fire once locked and in 6-40 tiles
        if (focus) order.target = focus.id;
        if (o.canMove && focus) {
          // stay at standoff: close in if too far, back off if too close
          const want = 22 * FP;
          if (inRange > want + 4 * FP) {
            const s = steerTo(u, focus.x, focus.y);
            if (s) { order.steer = s[0]; order.throttle = s[1]; }
          } else if (inRange < 8 * FP) {
            const s = steerTo(u, u.x * 2 - focus.x, u.y * 2 - focus.y);
            if (s) { order.steer = s[0]; order.throttle = s[1]; }
          }
          if (u.blocked) { order.throttle = -FP; order.steer = FP; }
        } else if (o.canMove) {
          // no contact: move to the best objective so the drone spots sooner
          const goal = pickObjective(o.objectives, u.x, u.y);
          if (goal) {
            const s = steerTo(u, goal[0], goal[1]);
            if (s) { order.steer = s[0]; order.throttle = s[1]; }
          }
          if (u.blocked) { order.throttle = -FP; order.steer = FP; }
        }
        if (focus && u.ammo !== 0 && u.reload === 0 && u.lockTarget === focus.id
            && u.lockTicks >= lockNeeded
            && inRange >= 6 * FP && inRange <= 40 * FP) order.fire = true;
      } else if (u.kind === "artillery") {
        // fallback for the default squad (scout + MBT + artillery): indirect
        // fire at the focus point when in 10-60 tiles and reloaded; keep the
        // range, and use the secondary MG when something gets close.
        if (focus && u.reload === 0 && u.ammo !== 0
            && inRange >= spec.gun.minRange && inRange <= spec.gun.maxRange) {
          order.fire = [focus.x, focus.y];
        } else if (focus && u.reload2 === 0 && inRange <= 8 * FP) {
          order.fire = true; // secondary MG
        }
        if (o.canMove) {
          if (focus && inRange < spec.gun.minRange) {
            const s = steerTo(u, u.x * 2 - focus.x, u.y * 2 - focus.y);
            if (s) { order.steer = s[0]; order.throttle = s[1]; }
          } else if (focus && inRange > spec.gun.maxRange) {
            const s = steerTo(u, focus.x, focus.y);
            if (s) { order.steer = s[0]; order.throttle = s[1]; }
          } else {
            const goal = pickObjective(o.objectives, u.x, u.y);
            if (goal) {
              const s = steerTo(u, goal[0], goal[1]);
              if (s) { order.steer = s[0]; order.throttle = s[1]; }
            }
          }
          if (u.blocked) { order.throttle = -FP; order.steer = FP; }
        }
      } else if (u.kind === "mbt") {
        // brawler: resupply at spawn when low on rounds, else fight
        if (u.ammo !== -1 && u.ammo <= 3) {
          if (o.canMove) {
            const d = dist(u.x, u.y, spawn[0], spawn[1]);
            if (d > 3 * FP) {
              const s = steerTo(u, spawn[0], spawn[1]);
              if (s) { order.steer = s[0]; order.throttle = s[1]; }
            }
          }
        } else if (focus && focus.kind !== "drone") {
          order.aimAt = [focus.x, focus.y];
          const aimed = Math.abs(angDiff(u.turret, angleTo(u.x, u.y, focus.x, focus.y))) <= spec.gun.aimTolerance;
          if (u.reload === 0 && aimed && inRange <= spec.gun.maxRange && u.ammo !== 0) order.fire = true;
          // halt while shooting: direct guns spread 0 when halted and steady.
          // Otherwise close to a firing position (25 tiles) instead of
          // wandering to objectives while the enemy shoots.
          if (o.canMove && !(u.reload === 0 && aimed && inRange <= spec.gun.maxRange)) {
            const goal = inRange > 25 * FP ? [focus.x, focus.y] : pickObjective(o.objectives, u.x, u.y);
            if (goal) {
              const s = steerTo(u, goal[0], goal[1]);
              if (s) { order.steer = s[0]; order.throttle = s[1]; }
            }
            if (u.blocked) { order.throttle = -FP; order.steer = FP; }
          }
        } else if (o.canMove) {
          const goal = pickObjective(o.objectives, u.x, u.y);
          if (goal) {
            const s = steerTo(u, goal[0], goal[1]);
            if (s) { order.steer = s[0]; order.throttle = s[1]; }
          }
          if (u.blocked) { order.throttle = -FP; order.steer = FP; }
        }
      }
      units.push(order);
    }

    const out = { units };
    if (o.tick >= sayAt) {
      sayAt = o.tick + 400;
      out.say = focus
        ? `noble-pika: engaging ${focus.kind}, ${o.score[0]}-${o.score[1]}`
        : `noble-pika: moving to objectives, ${o.score[0]}-${o.score[1]}`;
    }
    return out;
  },
};
