// Path helpers that work for both Linux/macOS ("/home/you/x") and Windows ("C:\Users\you\x") paths.
// On Windows, "::drives" is the "This PC" view above all drive roots.
// Loaded before app.js in the page; also loaded by tests/paths_test.mjs.
function makePaths(SEP, WIN, HOME) {
  const DRIVES = "::drives";
  const isRoot = p => (WIN ? /^[A-Za-z]:\\$/.test(p) : p === "/");
  const joinP = (dir, n) => (dir === DRIVES ? n : dir.endsWith(SEP) ? dir + n : dir + SEP + n);
  const parentOf = p => {
    if (p === DRIVES) return null;
    if (isRoot(p)) return WIN ? DRIVES : null;
    let q = p.slice(0, p.lastIndexOf(SEP));
    if (WIN && /^[A-Za-z]:$/.test(q)) q += SEP;
    return q || SEP;
  };
  const baseName = p => (p === DRIVES ? "This PC" : isRoot(p) ? p : p.slice(p.lastIndexOf(SEP) + 1));
  const isInside = (p, dir) => p !== dir && p.startsWith(dir.endsWith(SEP) ? dir : dir + SEP);
  const pretty = p => (p === DRIVES ? "This PC" : p === HOME ? "~" : isInside(p, HOME) ? "~" + p.slice(HOME.length) : p);
  const expand = v => (v === "~" ? HOME : v.startsWith("~/") || v.startsWith("~\\") ? HOME + SEP + v.slice(2) : v);
  // folders from the top down to p, for the clickable path: [[label, path], ...]
  const ancestors = p => {
    const out = [];
    for (let q = p; q !== null; q = parentOf(q)) out.unshift([baseName(q) || SEP, q]);
    return out;
  };
  return {SEP, WIN, DRIVES, isRoot, joinP, parentOf, baseName, isInside, pretty, expand, ancestors};
}
if (typeof module !== "undefined") module.exports = {makePaths};
