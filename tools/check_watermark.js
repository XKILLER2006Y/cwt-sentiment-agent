// Headless proof that the report watermark rebuilds itself after tampering.
const fs = require("fs");
const { JSDOM } = require("jsdom");

const html = fs.readFileSync(process.argv[2], "utf8");
const dom = new JSDOM(html, {
  runScripts: "dangerously",
  pretendToBeVisual: true,
  beforeParse(window) {
    if (!window.TextDecoder) window.TextDecoder = TextDecoder;
  },
});
const { window } = dom;
const { document } = window;

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const count = (sel) => document.querySelectorAll(sel).length;

(async () => {
  await wait(120);
  const facts = [];
  const ok = (label, cond) => facts.push([label, !!cond]);

  ok("initial wm nodes", count("#wmg .wm") === 4);
  ok("initial svg tiles", count("#wmg .wmv text") >= 12);

  // 1. delete the whole layer container
  document.getElementById("wmg").remove();
  await wait(1100);
  ok("rebuilt after delete", count("#wmg .wm") === 4 && count("#wmg .wmv text") >= 12);
  ok("rebuilt before page content", document.body.firstElementChild.id === "wmg");

  // 2. delete one visible layer only
  document.querySelector("#wmg .wm.a").remove();
  await wait(1100);
  ok("rebuilt after single-node delete", count("#wmg .wm") === 4);

  // 3. hide it with inline CSS
  const el = document.getElementById("wmg");
  el.style.display = "none";
  await wait(1100);
  const style = document.getElementById("wmg").getAttribute("style") || "";
  ok("display:none stripped", !/display\s*:\s*none/.test(style));
  ok("still visible", document.getElementById("wmg").style.display !== "none");

  // 4. banner stays down unless the guard itself fails
  const banner = document.getElementById("wmbanner");
  ok("no false tamper banner", !banner || banner.style.display !== "block");

  for (const [label, pass] of facts) console.log(`${pass ? "PASS" : "FAIL"}  ${label}`);
  const failed = facts.filter(([, pass]) => !pass).length;
  console.log(`\n${facts.length - failed}/${facts.length} checks passed`);
  window.close();
  process.exit(failed ? 1 : 0);
})();
