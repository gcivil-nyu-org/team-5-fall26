const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { resolve } = require("node:path");
const vm = require("node:vm");

const source = readFileSync(resolve(__dirname, "../static/accounts/private-history.js"), "utf8");

function setup() {
    const handlers = {};
    const style = { visibility: "" };
    const reloadVisibility = [];
    vm.runInNewContext(source, {
        window: {
            addEventListener: (name, handler) => { handlers[name] = handler; },
            location: { reload: () => { reloadVisibility.push(style.visibility); } },
        },
        document: { documentElement: { style } },
    });
    return {
        fire: (name, persisted) => handlers[name]({ persisted }),
        style,
        reloadVisibility,
    };
}

test("normal navigation does not hide or reload the page", () => {
    const page = setup();
    page.fire("pageshow", false);
    page.fire("pagehide", false);
    assert.equal(page.style.visibility, "");
    assert.deepEqual(page.reloadVisibility, []);
});

test("private history snapshots are hidden before being saved", () => {
    const page = setup();
    page.fire("pagehide", true);
    assert.equal(page.style.visibility, "hidden");
    assert.deepEqual(page.reloadVisibility, []);
});

test("restored snapshots stay hidden until a fresh response arrives", () => {
    const page = setup();
    page.fire("pagehide", true);
    page.fire("pageshow", true);
    assert.equal(page.style.visibility, "hidden");
    assert.deepEqual(page.reloadVisibility, ["hidden"]);
});

test("restoration hides the page even if no prior pagehide was observed", () => {
    const page = setup();
    page.fire("pageshow", true);
    assert.equal(page.style.visibility, "hidden");
    assert.deepEqual(page.reloadVisibility, ["hidden"]);
});
