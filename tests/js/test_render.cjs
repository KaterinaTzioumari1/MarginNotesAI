// Load app.js in a sandbox with a minimal fake "document" and test the pure functions.
const fs = require("fs");
const vm = require("vm");

const code = fs.readFileSync(process.argv[2], "utf8");
const sandbox = {
  document: { addEventListener() {}, querySelector() { return null; }, querySelectorAll() { return []; } },
  console, performance: { now: () => 0 }, setInterval() {}, clearInterval() {},
};
vm.createContext(sandbox);
vm.runInContext(code + "\nthis.renderMarkdown = renderMarkdown; this.escapeHtml = escapeHtml;", sandbox);

const valid = new Set(["S1", "S2"]);
let failures = 0;
function check(name, condition, detail) {
  console.log(`${condition ? "PASS" : "FAIL"}  ${name}${condition ? "" : "\n      " + detail}`);
  if (!condition) failures += 1;
}

let html = sandbox.renderMarkdown('<script>alert("x")</script> <img src=x onerror=alert(1)> **bold** [S1]', valid);
check("script tag is escaped", !html.includes("<script") && html.includes("&lt;script&gt;"), html);
check("img/onerror is escaped", !html.includes("<img") && html.includes("&lt;img"), html);
check("bold works", html.includes("<strong>bold</strong>"), html);
check("valid citation becomes a chip", html.includes('data-source="S1"'), html);

html = sandbox.renderMarkdown("Text [S1, S2] and [S9].", valid);
check("grouped citations -> two chips", (html.match(/class="cite"/g) || []).length === 3 && html.includes('data-source="S2"'), html);
check("unknown citation marked with ?", html.includes("S9?") && !html.includes('data-source="S9"'), html);

html = sandbox.renderMarkdown("Intro\n* one [S1]\n* two\n\n1. first\n2. second\n### Heading", valid);
check("bullet list", html.includes("<ul><li>one"), html);
check("numbered list", html.includes("<ol><li>first</li><li>second</li></ol>"), html);
check("heading", html.includes("<h4>Heading</h4>"), html);

html = sandbox.renderMarkdown('**<b onclick="x">hi</b>**', valid);
check("HTML inside bold stays escaped", !html.includes("<b ") && html.includes("&lt;b onclick"), html);

console.log(failures ? `\n${failures} check(s) FAILED` : "\nAll checks passed");
process.exit(failures ? 1 : 0);
