const { test } = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { resolve } = require("node:path");
const vm = require("node:vm");

const source = readFileSync(resolve(__dirname, "../static/events/refresh-history.js"), "utf8");

function setup() {
    let reloads = 0;
    const handlers = {};
    vm.runInNewContext(source, {
        window: {
            addEventListener: (name, handler) => { handlers[name] = handler; },
            location: { reload: () => { reloads++; } },
        },
    });
    return {
        show: (persisted) => handlers.pageshow({ persisted }),
        reloads: () => reloads,
    };
}

test("normal navigation and reload do not trigger another reload", () => {
    const page = setup();
    page.show(false);
    page.show(false);
    assert.equal(page.reloads(), 0);
});

test("restoring a cached page refreshes the server-rendered registration state", () => {
    const page = setup();
    page.show(true);
    assert.equal(page.reloads(), 1);
    page.show(false);
    assert.equal(page.reloads(), 1);
});
