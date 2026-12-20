// Evaluates cases from stdin with the card's own source. Argument: the card's folder.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = path.join(process.argv[2], "src");
const files = ["util.js", "alarms.js", "rules.js", "format.js", "display/wire.js"];
const code = files.map((f) => fs.readFileSync(path.join(src, f), "utf8")).join("\n");
const run = vm.runInNewContext(
  code + `
;(cases) => cases.map(({ slot, states, decimal, pack, tinted }) => {
  if (pack) return displayWorstBytes(pack.width, pack.height, pack.slots, pack.taps, tinted);
  const r = displayEval(slot, states, decimal);
  return [r.text, displayWireText(r.text), r.state, slot.k === "M" ? displayBody(slot, states) : null];
})`,
  { Intl }
);
const cases = JSON.parse(fs.readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(run(cases)));
