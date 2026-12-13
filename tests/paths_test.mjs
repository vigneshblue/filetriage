// Unit tests for filetriage/ui/paths.js with Linux/macOS-style and Windows-style paths.
// Usage: node tests/paths_test.mjs
import {createRequire} from "module";
const require = createRequire(import.meta.url);
const {makePaths} = require("../filetriage/ui/paths.js");
const results = [];
const eq = (name, got, want) => results.push([JSON.stringify(got) === JSON.stringify(want), name, `got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`]);

const P = makePaths("/", false, "/home/ana");
eq("posix join", P.joinP("/home/ana", "x.txt"), "/home/ana/x.txt");
eq("posix join at root", P.joinP("/", "etc"), "/etc");
eq("posix parent", P.parentOf("/home/ana/x.txt"), "/home/ana");
eq("posix parent of top folder is /", P.parentOf("/home"), "/");
eq("posix root has no parent", P.parentOf("/"), null);
eq("posix name", P.baseName("/home/ana/x.txt"), "x.txt");
eq("posix pretty home", P.pretty("/home/ana/Desktop"), "~/Desktop");
eq("posix pretty not fooled by /home/anabel", P.pretty("/home/anabel"), "/home/anabel");
eq("posix inside", [P.isInside("/a/b/c", "/a/b"), P.isInside("/a/bc", "/a/b"), P.isInside("/a", "/")], [true, false, true]);
eq("posix expand ~", [P.expand("~"), P.expand("~/Docs"), P.expand("/tmp")], ["/home/ana", "/home/ana/Docs", "/tmp"]);
eq("posix path parts", P.ancestors("/home/ana"), [["/", "/"], ["home", "/home"], ["ana", "/home/ana"]]);

const W = makePaths("\\", true, "C:\\Users\\ana");
eq("win join", W.joinP("C:\\Users\\ana", "x.txt"), "C:\\Users\\ana\\x.txt");
eq("win join at drive root", W.joinP("C:\\", "Windows"), "C:\\Windows");
eq("win join from This PC", W.joinP("::drives", "D:\\"), "D:\\");
eq("win parent", W.parentOf("C:\\Users\\ana\\x.txt"), "C:\\Users\\ana");
eq("win parent of top folder is the drive", W.parentOf("C:\\Users"), "C:\\");
eq("win parent of a drive is This PC", W.parentOf("D:\\"), "::drives");
eq("win This PC has no parent", W.parentOf("::drives"), null);
eq("win names", [W.baseName("C:\\Users\\ana\\x.txt"), W.baseName("C:\\"), W.baseName("::drives")], ["x.txt", "C:\\", "This PC"]);
eq("win pretty", [W.pretty("C:\\Users\\ana\\Desktop"), W.pretty("D:\\Music")], ["~\\Desktop", "D:\\Music"]);
eq("win expand ~", [W.expand("~\\Docs"), W.expand("~/Docs")], ["C:\\Users\\ana\\Docs", "C:\\Users\\ana\\Docs"]);
eq("win path parts", W.ancestors("C:\\Users\\ana"), [["This PC", "::drives"], ["C:\\", "C:\\"], ["Users", "C:\\Users"], ["ana", "C:\\Users\\ana"]]);

const ok = results.filter(r => r[0]).length;
for (const [p, n, d] of results) console.log((p ? "  PASS " : "  FAIL ") + n + (p ? "" : "   -> " + d));
console.log(`Paths: ${ok}/${results.length} passed`);
process.exit(ok === results.length ? 0 : 1);
