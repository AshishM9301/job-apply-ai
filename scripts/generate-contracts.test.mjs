/**
 * Unit tests for the $ref inliner in scripts/generate-contracts.mjs.
 *
 * Run: node --test scripts/generate-contracts.test.mjs
 * Uses only Node built-ins (node:test, node:assert); no new dependency.
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { inlineRefs } from "./generate-contracts.mjs";

const root = {
  $defs: {
    Leaf: { type: "string", description: "leaf" },
    Inner: {
      type: "object",
      properties: { leaf: { $ref: "#/$defs/Leaf" } },
    },
    Outer: {
      type: "object",
      properties: { inner: { $ref: "#/$defs/Inner" } },
    },
    Node: {
      type: "object",
      properties: { child: { $ref: "#/$defs/Node" } },
    },
    Shared: { type: "object", properties: { value: { type: "number" } } },
  },
};

test("nested $ref is fully inlined", () => {
  const result = inlineRefs({ $ref: "#/$defs/Outer" }, root);
  const inner = result.properties.inner;
  assert.equal(inner.type, "object");
  assert.equal(inner.properties.leaf.type, "string");
  assert.equal(inner.properties.leaf.description, "leaf");
});

test("a shared definition inlines the same content deterministically", () => {
  const first = inlineRefs({ $ref: "#/$defs/Inner" }, root);
  const second = inlineRefs({ $ref: "#/$defs/Inner" }, root);
  assert.deepEqual(first, second);

  const viaOuter = inlineRefs({ $ref: "#/$defs/Outer" }, root).properties.inner;
  assert.deepEqual(viaOuter, first);
});

test("recursive $ref is rejected with a clear error", () => {
  assert.throws(
    () => inlineRefs({ $ref: "#/$defs/Node" }, root),
    /recursive \$ref is not supported: #\/\$defs\/Node/,
  );
});

test("conflicting $ref overrides are rejected", () => {
  assert.throws(
    () => inlineRefs({ $ref: "#/$defs/Shared", type: "string" }, root),
    /conflicting \$ref override for #\/\$defs\/Shared: type/,
  );
});

test("no $ref or $defs remains in the output", () => {
  const serialized = JSON.stringify(inlineRefs({ $ref: "#/$defs/Outer" }, root));
  assert.ok(!serialized.includes('"$ref"'));
  assert.ok(!serialized.includes('"$defs"'));
});
