const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const target = path.join(root, "static", "vendor");

const files = [
  { name: "htmx.min.js", candidates: ["htmx.org/dist/htmx.min.js"] },
  { name: "alpine.min.js", candidates: ["alpinejs/dist/cdn.min.js"] },
  {
    name: "chart.umd.js",
    candidates: ["chart.js/dist/chart.umd.js", "chart.js/dist/chart.umd.min.js"],
  },
];

const stripSourceMapComment = (text) =>
  text.replace(/^\s*\/\/[#@]\s*sourceMappingURL=.*$/gm, "");

fs.mkdirSync(target, { recursive: true });

for (const file of files) {
  const source = file.candidates
    .map((candidate) => path.join(root, "node_modules", candidate))
    .find((candidate) => fs.existsSync(candidate));

  if (!source) {
    console.error(
      `Could not find ${file.candidates.join(" or ")} in node_modules. Run "npm install" first.`
    );
    process.exit(1);
  }

  const contents = stripSourceMapComment(fs.readFileSync(source, "utf8"));
  fs.writeFileSync(path.join(target, file.name), contents);
  console.log(`static/vendor/${file.name}`);
}
