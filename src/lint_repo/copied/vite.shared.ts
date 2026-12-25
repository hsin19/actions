// The TypeScript standard my repositories share. The original is in hsin19/actions (src/lint_repo/copied):
// change it there, and `lint-repo --fix` brings it here. What only one project needs belongs in its own
// vite.config.ts.
import type { UserConfig } from "vite-plus";

export const fmt = {
    printWidth: 100,
    tabWidth: 4,
    sortImports: { newlinesBetween: false },
    overrides: [
        // Markdown too, so that the JSON and YAML it quotes look like the files they come from.
        { files: ["*.json", "*.jsonc", "*.md"], options: { tabWidth: 2 } },
        { files: ["*.yml", "*.yaml"], options: { tabWidth: 2, singleQuote: true } },
    ],
} satisfies UserConfig["fmt"];

/** Where a crash is a failing test rather than a bug a user meets. */
const tests = ["**/*.{test,spec}.{ts,tsx}", "**/{tests,e2e}/**"];

// ESLint's recommended set and typescript-eslint's strictTypeChecked. Oxlint has most of them in
// `correctness`; the rules listed here are the ones it files elsewhere. `no-dynamic-delete` is left
// out: `delete record[key]` is how a record loses a key, and the rule only moves it to
// Reflect.deleteProperty. Projects with Svelte lint with ESLint instead (eslint.shared.js), because
// Oxlint cannot read a component's template.
export const lint = {
    plugins: ["typescript", "oxc", "unicorn"],
    // typeCheck reports type errors too, so there is no separate tsc step.
    options: { typeAware: true, typeCheck: true, denyWarnings: true },
    jsPlugins: [{ name: "vite-plus", specifier: "vite-plus/oxlint-plugin" }],
    categories: { correctness: "error" },
    rules: {
        "no-array-constructor": "error",
        "no-case-declarations": "error",
        "no-empty": "error",
        "no-fallthrough": "error",
        "no-prototype-builtins": "error",
        "no-regex-spaces": "error",
        "no-unexpected-multiline": "error",
        "no-useless-assignment": "error",
        "no-useless-constructor": "error",
        "no-var": "error",
        "prefer-const": "error",
        "prefer-rest-params": "error",
        "prefer-spread": "error",
        "preserve-caught-error": "error",
        "no-unused-vars": [
            "error",
            {
                argsIgnorePattern: "^_",
                varsIgnorePattern: "^_",
                destructuredArrayIgnorePattern: "^_",
            },
        ],
        "typescript/ban-ts-comment": ["error", { minimumDescriptionLength: 10 }],
        // `() => close()` reads fine; the hazard is using the result of a void call.
        "typescript/no-confusing-void-expression": ["error", { ignoreArrowShorthand: true }],
        "typescript/no-deprecated": "error",
        "typescript/no-empty-object-type": "error",
        "typescript/no-explicit-any": "error",
        "typescript/no-extraneous-class": "error",
        "typescript/no-generated-empty-object-type": "error",
        "typescript/no-invalid-void-type": "error",
        "typescript/no-misused-promises": "error",
        "typescript/no-mixed-enums": "error",
        "typescript/no-namespace": "error",
        "typescript/no-non-null-asserted-nullish-coalescing": "error",
        "typescript/no-non-null-assertion": "error",
        "typescript/no-require-imports": "error",
        "typescript/no-unnecessary-boolean-literal-compare": "error",
        "typescript/no-unnecessary-condition": "error",
        "typescript/no-unnecessary-template-expression": "error",
        "typescript/no-unnecessary-type-arguments": "error",
        "typescript/no-unnecessary-type-assertion": "error",
        "typescript/no-unnecessary-type-constraint": "error",
        "typescript/no-unnecessary-type-conversion": "error",
        "typescript/no-unnecessary-type-parameters": "error",
        "typescript/no-unsafe-argument": "error",
        "typescript/no-unsafe-assignment": "error",
        "typescript/no-unsafe-call": "error",
        "typescript/no-unsafe-class-instance-assignment": "error",
        "typescript/no-unsafe-enum-assignment": "error",
        "typescript/no-unsafe-enum-comparison": "error",
        "typescript/no-unsafe-function-type": "error",
        "typescript/no-unsafe-member-access": "error",
        "typescript/no-unsafe-return": "error",
        "typescript/only-throw-error": "error",
        "typescript/prefer-literal-enum-member": "error",
        "typescript/prefer-promise-reject-errors": "error",
        "typescript/prefer-reduce-type-parameter": "error",
        "typescript/prefer-return-this-type": "error",
        "typescript/related-getter-setter-pairs": "error",
        "typescript/require-await": "error",
        "typescript/restrict-plus-operands": [
            "error",
            {
                allowAny: false,
                allowBoolean: false,
                allowNullish: false,
                allowNumberAndString: false,
                allowRegExp: false,
            },
        ],
        // Interpolating a numeric constant into a message is not the hazard this
        // rule guards against — that is objects rendering as "[object Object]".
        "typescript/restrict-template-expressions": ["error", { allowNumber: true }],
        "typescript/return-await": ["error", "error-handling-correctness-only"],
        "typescript/unified-signatures": "error",
        "typescript/use-unknown-in-catch-callback-variable": "error",
        "vite-plus/prefer-vite-plus-imports": "error",
    },
    overrides: [{ files: tests, rules: { "typescript/no-non-null-assertion": "off" } }],
} satisfies UserConfig["lint"];
