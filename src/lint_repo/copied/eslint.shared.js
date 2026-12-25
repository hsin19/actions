// The ESLint half of the TypeScript standard my repositories share, for projects with Svelte: Oxlint cannot read
// a component's template. The original is in hsin19/actions (src/lint_repo/copied), next to vite.shared.ts:
// change it there, and `lint-repo --fix` brings it here. What only one project needs belongs in its own
// eslint.config.js.
import js from "@eslint/js";
import svelte from "eslint-plugin-svelte";
import { defineConfig } from "eslint/config";
import globals from "globals";
import ts from "typescript-eslint";

/** Where a crash is a failing test rather than a bug a user meets. */
const tests = ["**/*.{test,spec}.ts", "**/{tests,e2e}/**"];

/** @type {import("eslint").Linter.RuleEntry} */
const unusedVars = [
    "error",
    { argsIgnorePattern: "^_", varsIgnorePattern: "^_", destructuredArrayIgnorePattern: "^_" },
];

/**
 * What `vite-plus/prefer-vite-plus-imports` checks for Oxlint, which ESLint cannot load.
 * @type {import("eslint").Rule.RuleModule}
 */
const preferVitePlusImports = {
    meta: {
        type: "problem",
        messages: {
            refused: 'Import this from "{{instead}}": Vite+ brings its own Vite and Vitest.',
        },
    },
    create: (context) => ({
        ImportDeclaration(node) {
            const [, tool, rest = ""] =
                /^(vite|vitest)(\/.*)?$/.exec(String(node.source.value)) ?? [];
            if (!tool || rest === "/client") return;
            const instead =
                tool === "vite" || rest === "/config" ? "vite-plus" : `vite-plus/test${rest}`;
            context.report({ node: node.source, messageId: "refused", data: { instead } });
        },
    }),
};

/**
 * @param {{ tsconfigRootDir: string, svelteConfig?: object }} project
 */
export function shared({ tsconfigRootDir, svelteConfig }) {
    const typed = { projectService: true, tsconfigRootDir, extraFileExtensions: [".svelte"] };
    return defineConfig(
        js.configs.recommended,
        ts.configs.recommended,
        svelte.configs.recommended,
        {
            // A disable that no longer disables anything goes: it would hide the next mistake on its line.
            linterOptions: { reportUnusedDisableDirectives: "error" },
            languageOptions: { globals: { ...globals.browser, ...globals.node } },
            plugins: { shared: { rules: { "prefer-vite-plus-imports": preferVitePlusImports } } },
            rules: {
                // TypeScript already reports undefined names, and knows about ambient types.
                "no-undef": "off",
                "@typescript-eslint/no-unused-vars": unusedVars,
                "shared/prefer-vite-plus-imports": "error",
            },
        },
        {
            files: ["**/*.ts"],
            extends: [ts.configs.strictTypeChecked],
            languageOptions: { parserOptions: typed },
            rules: {
                "@typescript-eslint/no-unused-vars": unusedVars,
                // `delete record[key]` is how a record loses a key; the rule only moves it to
                // Reflect.deleteProperty.
                "@typescript-eslint/no-dynamic-delete": "off",
                // `() => close()` reads fine; the hazard is using the result of a void call.
                "@typescript-eslint/no-confusing-void-expression": [
                    "error",
                    { ignoreArrowShorthand: true },
                ],
                // Interpolating a number into a message is not the hazard this rule guards against:
                // that is objects rendering as "[object Object]".
                "@typescript-eslint/restrict-template-expressions": [
                    "error",
                    { allowNumber: true },
                ],
            },
        },
        {
            files: ["**/*.svelte", "**/*.svelte.ts", "**/*.svelte.js"],
            languageOptions: { parserOptions: { ...typed, parser: ts.parser, svelteConfig } },
        },
        {
            // Only the promise rules, not the whole strict set: the `no-unsafe-*` rules fire on the `any`s
            // svelte2tsx emits for template bindings. `no-misused-promises` knows only JSX attributes, so
            // `onclick={asyncFn}` still passes; these three cover the `<script>` block.
            files: ["**/*.svelte"],
            rules: {
                "@typescript-eslint/await-thenable": "error",
                "@typescript-eslint/no-floating-promises": "error",
                "@typescript-eslint/no-misused-promises": "error",
            },
        },
        { files: tests, rules: { "@typescript-eslint/no-non-null-assertion": "off" } },
    );
}
