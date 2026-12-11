// verify_replay.mjs — re-simulate a battle.training match replay with the
// arena's own public SDK, the same check the ladder's viewer runs.
//
//   node verify_replay.mjs m_6255709baef1 [--game 1]
//
// It downloads the replay (.jsonl) from the public API, the simulator
// (arena-sim.mjs) from the arena's official SDK URL when it is not already
// sitting next to this file, and the rules for the replay's version from the
// arena's live rules endpoint — the SDK bundle does not ship s3.0.1 (its
// rulesFor("s3.0.1") falls back to s1.2.0), so the live rules are what make
// the hash check pass. Then it re-simulates the recorded orders under those
// rules and reports OK or the first mismatching tick.
//
// No key is needed: replays are public data (CC BY 4.0).

import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";
import { dirname, join } from "node:path";

const SDK_URL = "https://api.battle.training/sdk/arena-sim.mjs";
const REPLAY_URL = (id, game) =>
  `https://api.battle.training/api/replays/${id}.jsonl?game=${game}`;

const here = dirname(fileURLToPath(import.meta.url));

async function fetchText(url, what) {
  const res = await fetch(url, { headers: { "User-Agent": "battle-training-verify-replay/1.0" } });
  if (!res.ok) throw new Error(`could not download ${what} (${res.status} ${url})`);
  return res.text();
}

async function loadSdk() {
  const local = join(here, "arena-sim.mjs");
  if (!existsSync(local)) {
    console.log(`downloading the official simulator from ${SDK_URL} ...`);
    writeFileSync(local, await fetchText(SDK_URL, "the arena simulator"));
  }
  return import(pathToFileURL(local).href);
}

function parseArgs(argv) {
  const args = { game: 1 };
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--game") args.game = Number(argv[++i]);
    else rest.push(argv[i]);
  }
  args.match = rest[0];
  return args;
}

const { match, game } = parseArgs(process.argv.slice(2));
if (!match) {
  console.error("usage: node verify_replay.mjs <match-id> [--game N]");
  process.exit(2);
}

const replayText = await fetchText(REPLAY_URL(match, game), "the replay");
const { decodeReplay, verifyReplay } = await loadSdk();
const replay = decodeReplay(replayText);
// Rules come from the live endpoint, not the SDK bundle (see header comment).
const rulesJson = JSON.parse(
  await fetchText(
    `https://api.battle.training/api/rules?version=${replay.header.rulesVersion}`,
    "the live rules",
  ),
);
const result = verifyReplay(replay, { rules: rulesJson.rules });
console.log(`match ${match} game ${game}: ${replay.header.bots.map((b) => b.name).join(" vs ")}`);
console.log(`rules ${replay.header.rulesVersion}, ${replay.ticks.length} ticks`);
if (result.ok) {
  console.log("replay verifies: OK — every recorded order re-simulates exactly.");
} else {
  console.log(`replay DOES NOT verify: ${result.reason} at tick ${result.firstMismatch}`);
  process.exit(1);
}
